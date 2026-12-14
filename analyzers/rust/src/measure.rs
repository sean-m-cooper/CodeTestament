use proc_macro2::Span;
use quote::ToTokens;
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};
use syn::{
    spanned::Spanned,
    visit::{self, Visit},
    *,
};

#[derive(Default, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Function {
    pub member: String,
    pub line: usize,
    pub column: usize,
    pub population: String,
    pub complexity: usize,
    pub statements: usize,
    pub decisions: BTreeMap<String, usize>,
    pub token_count: usize,
    pub unique_tokens: usize,
    pub async_owner: bool,
    pub public: bool,
    pub documented: bool,
    pub test: bool,
    pub ignored: bool,
    pub assertions: usize,
    pub fallible: bool,
    pub operations: Vec<Operation>,
    pub macro_calls: usize,
}
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Operation {
    pub kind: String,
    pub line: usize,
    pub documented: bool,
    pub detail: String,
}
#[derive(Default, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct FileFacts {
    file: String,
    functions: Vec<Function>,
    imports: BTreeSet<String>,
    macros: usize,
    conditional_items: usize,
    test_modules: Vec<String>,
    pub diagnostics: Vec<String>,
}
fn attrs_test(attrs: &[Attribute]) -> bool {
    attrs.iter().any(|a| {
        a.path().segments.last().is_some_and(|s| s.ident == "test")
            || (a.path().is_ident("cfg")
                && a.meta.to_token_stream().to_string().replace(' ', "") == "cfg(test)")
    })
}
fn attr(attrs: &[Attribute], name: &str) -> bool {
    attrs.iter().any(|a| a.path().is_ident(name))
}
fn documented(attrs: &[Attribute]) -> bool {
    attrs
        .iter()
        .any(|a| a.path().is_ident("doc") && a.meta.to_token_stream().to_string().len() > 10)
}
fn safety_doc(attrs: &[Attribute]) -> bool {
    let text = attrs
        .iter()
        .filter_map(|a| {
            if a.path().is_ident("doc") {
                if let Meta::NameValue(meta) = &a.meta {
                    if let Expr::Lit(ExprLit {
                        lit: Lit::Str(value),
                        ..
                    }) = &meta.value
                    {
                        return Some(value.value());
                    }
                }
            }
            None
        })
        .collect::<Vec<_>>()
        .join("\n")
        .to_ascii_lowercase();
    text.find("safety").is_some_and(|index| {
        text[index + 6..]
            .trim_matches(|c: char| !c.is_alphanumeric())
            .len()
            >= 12
    })
}
fn path_name(p: &Path) -> String {
    p.segments
        .iter()
        .map(|s| s.ident.to_string())
        .collect::<Vec<_>>()
        .join("::")
}
fn use_targets(tree: &UseTree, prefix: Vec<String>, out: &mut BTreeSet<String>) {
    match tree {
        UseTree::Path(p) => {
            let mut next = prefix;
            next.push(p.ident.to_string());
            use_targets(&p.tree, next, out)
        }
        UseTree::Group(g) => {
            for item in &g.items {
                use_targets(item, prefix.clone(), out)
            }
        }
        UseTree::Name(n) => {
            out.insert(if prefix.is_empty() {
                n.ident.to_string()
            } else {
                prefix.join("::")
            });
        }
        UseTree::Rename(n) => {
            out.insert(if prefix.is_empty() {
                n.ident.to_string()
            } else {
                prefix.join("::")
            });
        }
        UseTree::Glob(_) => {
            out.insert(prefix.join("::"));
        }
    }
}
// A nearby explanatory source comment is evidence of intent, not proof of correctness.
fn rationale(source: &str, line: usize) -> bool {
    let preceding: Vec<_> = source.lines().take(line.saturating_sub(1)).collect();
    for text in preceding.into_iter().rev().take(3) {
        if explanatory_comment(text) {
            return true;
        }
        let text = text.trim();
        if !text.is_empty()
            && !text.starts_with("//")
            && !text.starts_with("/*")
            && !text.starts_with('*')
        {
            break;
        }
    }
    false
}
fn explanatory_comment(text: &str) -> bool {
    let text = text.trim();
    (text.starts_with("//") || text.starts_with("/*") || text.starts_with('*'))
        && text
            .trim_matches(|c: char| c == '/' || c == '*' || c.is_whitespace())
            .len()
            >= 12
}
// Literal contents must never masquerade as explanatory comments (including raw strings).
fn comment_source(source: &str) -> String {
    fn mask(tokens: proc_macro2::TokenStream, starts: &[Vec<usize>], bytes: &mut [u8]) {
        for token in tokens {
            match token {
                proc_macro2::TokenTree::Group(group) => mask(group.stream(), starts, bytes),
                proc_macro2::TokenTree::Literal(literal) => {
                    let span = literal.span();
                    let start = span.start();
                    let end = span.end();
                    if start.line > 0 && end.line > 0 && end.line <= starts.len() {
                        let from = starts[start.line - 1][start.column];
                        let to = starts[end.line - 1][end.column];
                        for byte in &mut bytes[from..to] {
                            if *byte != b'\n' && *byte != b'\r' {
                                *byte = b' ';
                            }
                        }
                    }
                }
                _ => {}
            }
        }
    }
    let mut bytes = source.as_bytes().to_vec();
    let mut offset = 0;
    let starts: Vec<Vec<usize>> = source
        .split_inclusive('\n')
        .map(|line| {
            let positions = line
                .char_indices()
                .map(|(i, _)| offset + i)
                .chain(std::iter::once(offset + line.len()))
                .collect();
            offset += line.len();
            positions
        })
        .collect();
    if let Ok(tokens) = source.parse() {
        mask(tokens, &starts, &mut bytes);
    }
    String::from_utf8(bytes).unwrap_or_default()
}
struct Body<'a> {
    result: Function,
    source: &'a str,
    seen_tokens: Vec<String>,
    safety_context: bool,
    safety_frames: Vec<(usize, bool)>,
}
impl Body<'_> {
    fn scan_safety_comment(&mut self, until: usize) {
        if let Some((cursor, pending)) = self.safety_frames.last_mut() {
            if until > *cursor {
                *pending |= self
                    .source
                    .lines()
                    .skip(cursor.saturating_sub(1))
                    .take(until - *cursor)
                    .any(|line| {
                        explanatory_comment(line) && line.to_ascii_lowercase().contains("safety:")
                    });
                *cursor = until;
            }
        }
    }
    fn decision(&mut self, kind: &str, count: usize) {
        *self.result.decisions.entry(kind.into()).or_default() += count;
    }
    fn operation(&mut self, kind: &str, span: Span, detail: String, explicit: bool) {
        self.result.operations.push(Operation {
            kind: kind.into(),
            line: span.start().line,
            documented: explicit
                || (kind == "unsafeBlock" && self.safety_context)
                || rationale(self.source, span.start().line),
            detail,
        });
    }
}
impl<'ast> Visit<'ast> for Body<'_> {
    fn visit_block(&mut self, node: &'ast Block) {
        let inherited = self
            .safety_frames
            .last_mut()
            .is_some_and(|(_, pending)| std::mem::take(pending));
        self.safety_frames
            .push((node.brace_token.span.open().start().line + 1, inherited));
        visit::visit_block(self, node);
        self.safety_frames.pop();
        if let Some((cursor, _)) = self.safety_frames.last_mut() {
            *cursor = node.brace_token.span.close().end().line + 1;
        }
    }
    // Nested declarations, closures and deferred async blocks own their bodies separately.
    fn visit_item(&mut self, _: &'ast Item) {
        if let Some((_, pending)) = self.safety_frames.last_mut() {
            *pending = false;
        }
    }
    fn visit_expr_closure(&mut self, _: &'ast ExprClosure) {
        if let Some((_, pending)) = self.safety_frames.last_mut() {
            *pending = false;
        }
    }
    fn visit_expr_async(&mut self, _: &'ast ExprAsync) {
        if let Some((_, pending)) = self.safety_frames.last_mut() {
            *pending = false;
        }
    }
    fn visit_stmt(&mut self, node: &'ast Stmt) {
        self.scan_safety_comment(node.span().start().line);
        if !matches!(node, Stmt::Item(_)) {
            self.result.statements += 1;
        }
        visit::visit_stmt(self, node);
        if let Some((cursor, _)) = self.safety_frames.last_mut() {
            *cursor = node.span().end().line + 1;
        }
    }
    fn visit_expr_if(&mut self, n: &'ast ExprIf) {
        self.decision("if", 1);
        visit::visit_expr_if(self, n);
    }
    fn visit_expr_while(&mut self, n: &'ast ExprWhile) {
        self.decision("while", 1);
        visit::visit_expr_while(self, n);
    }
    fn visit_expr_for_loop(&mut self, n: &'ast ExprForLoop) {
        self.decision("for", 1);
        visit::visit_expr_for_loop(self, n);
    }
    fn visit_expr_loop(&mut self, n: &'ast ExprLoop) {
        self.decision("loop", 1);
        visit::visit_expr_loop(self, n);
    }
    fn visit_expr_match(&mut self, n: &'ast ExprMatch) {
        self.decision("matchAlternatives", n.arms.len().saturating_sub(1));
        self.decision(
            "matchGuards",
            n.arms.iter().filter(|a| a.guard.is_some()).count(),
        );
        visit::visit_expr_match(self, n);
    }
    fn visit_expr_binary(&mut self, n: &'ast ExprBinary) {
        if matches!(n.op, BinOp::And(_) | BinOp::Or(_)) {
            self.decision("shortCircuit", 1);
        }
        visit::visit_expr_binary(self, n);
    }
    fn visit_expr_try(&mut self, n: &'ast ExprTry) {
        self.result.fallible = true;
        visit::visit_expr_try(self, n);
    }
    fn visit_expr_unsafe(&mut self, n: &'ast ExprUnsafe) {
        self.scan_safety_comment(n.unsafe_token.span.start().line);
        let carried = self
            .safety_frames
            .last_mut()
            .is_some_and(|(_, pending)| std::mem::take(pending));
        let first = n.block.brace_token.span.open().start().line;
        let last = n.block.brace_token.span.close().start().line;
        let inside = self
            .source
            .lines()
            .skip(first)
            .take(last.saturating_sub(first + 1).min(3))
            .any(explanatory_comment);
        self.operation(
            "unsafeBlock",
            n.unsafe_token.span,
            "unsafe block".into(),
            inside || carried,
        );
        visit::visit_expr_unsafe(self, n);
    }
    fn visit_expr_method_call(&mut self, n: &'ast ExprMethodCall) {
        let name = n.method.to_string();
        if ["unwrap", "unwrap_err", "expect", "expect_err"].contains(&name.as_str()) {
            self.result.fallible = true;
            let explicit=name.starts_with("expect") && n.args.first().is_some_and(|a| matches!(a,Expr::Lit(ExprLit{lit:Lit::Str(s),..}) if s.value().trim().len() >= 12));
            self.operation("panicExtraction", n.method.span(), name, explicit);
        }
        visit::visit_expr_method_call(self, n);
    }
    fn visit_expr_call(&mut self, n: &'ast ExprCall) {
        if let Expr::Path(p) = n.func.as_ref() {
            let name = path_name(&p.path);
            // Fully qualified spellings only; no receiver-type or arbitrary alias inference.
            if [
                "std::thread::sleep",
                "std::thread::park",
                "std::fs::read",
                "std::fs::read_to_string",
                "std::fs::write",
                "std::fs::read_dir",
                "std::fs::metadata",
                "std::fs::symlink_metadata",
                "std::fs::canonicalize",
                "std::fs::copy",
                "std::fs::rename",
                "std::fs::remove_dir",
                "std::fs::remove_dir_all",
                "std::fs::remove_file",
                "std::fs::create_dir",
                "std::fs::create_dir_all",
                "std::fs::set_permissions",
                "std::fs::hard_link",
                "std::fs::File::open",
                "std::fs::File::create",
                "std::fs::File::create_new",
                "std::net::TcpStream::connect",
                "std::net::TcpListener::bind",
                "std::net::UdpSocket::bind",
            ]
            .contains(&name.as_str())
            {
                self.operation("blockingCall", n.span(), name, false);
            }
        }
        visit::visit_expr_call(self, n);
    }
    fn visit_macro(&mut self, n: &'ast Macro) {
        self.result.macro_calls += 1;
        let name = path_name(&n.path);
        if [
            "assert",
            "assert_eq",
            "assert_ne",
            "debug_assert",
            "debug_assert_eq",
            "debug_assert_ne",
        ]
        .contains(&name.as_str())
        {
            self.result.assertions += 1;
        }
        if name == "panic" || name == "todo" || name == "unimplemented" {
            self.result.fallible = true;
            self.operation("panicMacro", n.span(), name, false);
        }
        // Macro payloads are opaque: expansion may contain unknown branches and calls.
    }
    fn visit_ident(&mut self, n: &'ast Ident) {
        self.seen_tokens.push(n.to_string());
    }
    fn visit_lit(&mut self, n: &'ast Lit) {
        self.seen_tokens.push(n.to_token_stream().to_string());
    }
    fn visit_bin_op(&mut self, n: &'ast BinOp) {
        self.seen_tokens.push(n.to_token_stream().to_string());
    }
    fn visit_un_op(&mut self, n: &'ast UnOp) {
        self.seen_tokens.push(n.to_token_stream().to_string());
    }
}
struct Collector<'a> {
    out: FileFacts,
    source: &'a str,
    population: String,
    scopes: Vec<String>,
    safety_context: bool,
}
impl Collector<'_> {
    fn function(
        &mut self,
        name: String,
        span: Span,
        attrs: &[Attribute],
        visibility: bool,
        asynchronous: bool,
        output: bool,
        body: &Block,
    ) {
        let test = attrs_test(attrs) || self.population == "test";
        let mut visitor = Body {
            result: Function {
                member: [self.scopes.clone(), vec![name.clone()]]
                    .concat()
                    .join("::"),
                line: span.start().line,
                column: span.start().column,
                population: if test {
                    "test".into()
                } else {
                    self.population.clone()
                },
                async_owner: asynchronous,
                public: visibility,
                documented: documented(attrs),
                test: attrs
                    .iter()
                    .any(|a| a.path().segments.last().is_some_and(|s| s.ident == "test")),
                ignored: attr(attrs, "ignore"),
                fallible: output,
                ..Default::default()
            },
            source: self.source,
            seen_tokens: vec![],
            safety_frames: vec![],
            safety_context: self.safety_context || safety_doc(attrs),
        };
        visitor.visit_block(body);
        visitor.result.complexity = 1 + visitor.result.decisions.values().sum::<usize>();
        visitor.result.token_count = visitor.seen_tokens.len();
        visitor.result.unique_tokens = visitor.seen_tokens.iter().collect::<BTreeSet<_>>().len();
        self.out.functions.push(visitor.result);
        let prior = self.population.clone();
        if test {
            self.population = "test".into();
        }
        self.scopes.push(name);
        self.visit_block(body);
        self.scopes.pop();
        self.population = prior;
        self.out.conditional_items += attrs
            .iter()
            .filter(|a| a.path().is_ident("cfg") || a.path().is_ident("cfg_attr"))
            .count();
    }
}
impl<'ast> Visit<'ast> for Collector<'_> {
    fn visit_item_fn(&mut self, n: &'ast ItemFn) {
        let fallible = n
            .sig
            .output
            .to_token_stream()
            .to_string()
            .contains("Result");
        self.function(
            n.sig.ident.to_string(),
            n.sig.ident.span(),
            &n.attrs,
            matches!(n.vis, Visibility::Public(_)),
            n.sig.asyncness.is_some(),
            fallible,
            &n.block,
        );
    }
    fn visit_impl_item_fn(&mut self, n: &'ast ImplItemFn) {
        self.function(
            n.sig.ident.to_string(),
            n.sig.ident.span(),
            &n.attrs,
            matches!(n.vis, Visibility::Public(_)),
            n.sig.asyncness.is_some(),
            n.sig
                .output
                .to_token_stream()
                .to_string()
                .contains("Result"),
            &n.block,
        );
    }
    fn visit_trait_item_fn(&mut self, n: &'ast TraitItemFn) {
        if let Some(body) = &n.default {
            self.function(
                n.sig.ident.to_string(),
                n.sig.ident.span(),
                &n.attrs,
                true,
                n.sig.asyncness.is_some(),
                n.sig
                    .output
                    .to_token_stream()
                    .to_string()
                    .contains("Result"),
                body,
            );
        }
    }
    fn visit_item_impl(&mut self, n: &'ast ItemImpl) {
        let prior = self.safety_context;
        self.safety_context |= n.unsafety.is_some()
            && (rationale(self.source, n.impl_token.span.start().line) || safety_doc(&n.attrs));
        self.scopes.push(n.self_ty.to_token_stream().to_string());
        visit::visit_item_impl(self, n);
        self.scopes.pop();
        self.safety_context = prior;
    }
    fn visit_item_trait(&mut self, n: &'ast ItemTrait) {
        self.scopes.push(n.ident.to_string());
        visit::visit_item_trait(self, n);
        self.scopes.pop();
    }
    fn visit_item_mod(&mut self, n: &'ast ItemMod) {
        let prior = self.population.clone();
        if attrs_test(&n.attrs) {
            self.population = "test".into();
            if n.content.is_none() {
                self.out.test_modules.push(
                    [self.scopes.clone(), vec![n.ident.to_string()]]
                        .concat()
                        .join("/"),
                );
            }
        }
        self.scopes.push(n.ident.to_string());
        visit::visit_item_mod(self, n);
        self.scopes.pop();
        self.population = prior;
    }
    fn visit_expr_closure(&mut self, n: &'ast ExprClosure) {
        let name = format!(
            "closure@{}:{}",
            n.span().start().line,
            n.span().start().column
        );
        let body = if let Expr::Block(b) = n.body.as_ref() {
            b.block.clone()
        } else {
            syn::parse_quote!({ #n })
        };
        if matches!(n.body.as_ref(), Expr::Block(_)) {
            self.function(
                name,
                n.span(),
                &n.attrs,
                false,
                n.asyncness.is_some(),
                false,
                &body,
            );
        } else {
            let expression = n.body.as_ref();
            let body: Block = syn::parse_quote!({ #expression });
            self.function(
                name,
                n.span(),
                &n.attrs,
                false,
                n.asyncness.is_some(),
                false,
                &body,
            );
        }
    }
    fn visit_expr_async(&mut self, n: &'ast ExprAsync) {
        self.function(
            format!(
                "async@{}:{}",
                n.span().start().line,
                n.span().start().column
            ),
            n.span(),
            &n.attrs,
            false,
            true,
            false,
            &n.block,
        );
    }
    fn visit_item_use(&mut self, n: &'ast ItemUse) {
        if self.population == "production" && !matches!(n.vis, Visibility::Public(_)) {
            use_targets(&n.tree, vec![], &mut self.out.imports);
        }
    }
    fn visit_attribute(&mut self, n: &'ast Attribute) {
        if n.path().is_ident("cfg") || n.path().is_ident("cfg_attr") {
            self.out.conditional_items += 1;
        }
    }
    fn visit_macro(&mut self, _: &'ast Macro) {
        self.out.macros += 1;
    }
}
pub fn file(file: &str, source: &str, population: &str) -> FileFacts {
    let comments = comment_source(source);
    let mut collector = Collector {
        out: FileFacts {
            file: file.into(),
            ..Default::default()
        },
        source: &comments,
        population: population.into(),
        scopes: vec![],
        safety_context: false,
    };
    match syn::parse_file(source) {
        Ok(ast) => {
            if attrs_test(&ast.attrs) {
                collector.population = "test".into();
            }
            collector.visit_file(&ast);
            // A local std namespace makes spelling-only blocking matches ambiguous.
            if ast.items.iter().any(|i| matches!(i,Item::Mod(m) if m.ident=="std") || matches!(i,Item::Use(u) if u.tree.to_token_stream().to_string().contains("as std"))) {
            for f in &mut collector.out.functions { f.operations.retain(|o|o.kind!="blockingCall"); }
        }
        }
        Err(error) => collector.out.diagnostics.push(format!(
            "{}:{}: {}",
            error.span().start().line,
            error.span().start().column,
            error
        )),
    }
    collector.out
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn safety_heading_requires_explanation() {
        let f=file("a.rs","/// # Safety\nfn a(){unsafe{call();}}\n/// # Safety\n/// The pointer remains valid while this value is alive.\nfn b(){unsafe{call();}}","production");
        assert!(!f.functions[0].operations[0].documented);
        assert!(f.functions[1].operations[0].documented);
    }
    #[test]
    fn safety_comment_survives_setup_but_is_consumed_by_one_boundary() {
        let f=file("a.rs","fn a(){\n// SAFETY: the allocation remains valid for this view.\nlet x=1;\nlet y=2;\nlet z=3;\nlet ptr=unsafe{view(x,y,z)};\nlet other=unsafe{different()};\n}","production");
        assert_eq!(
            f.functions[0]
                .operations
                .iter()
                .map(|op| op.documented)
                .collect::<Vec<_>>(),
            vec![true, false]
        );
    }
    #[test]
    fn unicode_literals_and_matches_are_not_rationale_or_assertions() {
        let f = file("a.rs", "fn unicode(){let café=r#\"text\n// Not a safety comment in source code.\n\"#; unsafe{call();}} #[test] fn no_assert(){matches!(1,1);}", "production");
        assert!(f.diagnostics.is_empty());
        assert!(!f.functions[0].operations[0].documented);
        assert_eq!(f.functions[1].assertions, 0);
    }
    #[test]
    fn nested_ownership_and_match() {
        let f = file(
            "a.rs",
            "fn a(x:i32){let f=||{if true {1}else{2}}; match x{0=>(),1 if x>0=>(),_=>()}}",
            "production",
        );
        assert_eq!(f.functions.len(), 2);
        assert_eq!(f.functions[0].complexity, 4);
        assert_eq!(f.functions[1].complexity, 2);
    }
    #[test]
    fn tests_and_default_trait_bodies() {
        let f=file("a.rs","trait A{fn decl(); fn body(){}} #[cfg(test)] mod tests { #[test] #[ignore] fn x(){ assert!(true); } }","production");
        assert_eq!(f.functions.len(), 2);
        assert_eq!(f.functions[1].population, "test");
        assert!(f.functions[1].ignored);
    }
    #[test]
    fn parse_failures_are_not_empty_success() {
        assert!(!file("bad.rs", "fn {", "production").diagnostics.is_empty());
    }
    #[test]
    fn question_mark_not_complexity_and_expect_rationale() {
        let f=file("a.rs","fn a()->Result<(), E>{get()?; thing.expect(\"Invariant checked by constructor\"); Ok(())}","production");
        assert_eq!(f.functions[0].complexity, 1);
        assert!(f.functions[0].fallible);
        assert!(f.functions[0].operations[0].documented);
    }
}
