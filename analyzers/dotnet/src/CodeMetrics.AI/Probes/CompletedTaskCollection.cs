using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

namespace CodeMetrics.AI.Probes;

/// <summary>
/// Proves an element read such as <c>t.Task.Result</c> complete when <c>t</c> iterates a
/// materialized local collection <c>X</c> whose tasks an earlier statement awaited with
/// <c>Task.WhenAll(X)</c> or <c>Task.WhenAll(X.Select(p => p.Task))</c>. Lazy sequences are
/// not trusted because re-enumeration can create new tasks, and any other use of <c>X</c>
/// between the await and the read could replace an element.
/// </summary>
internal static class CompletedTaskCollection
{
    public static bool IsCompletedElement(SyntaxNode access, ExpressionSyntax receiver, SemanticModel model)
    {
        receiver = CompletedTaskAccess.Unwrap(receiver);
        ISymbol? member = null;
        if (receiver is MemberAccessExpressionSyntax { RawKind: (int)SyntaxKind.SimpleMemberAccessExpression } read)
        {
            member = model.GetSymbolInfo(read.Name).Symbol;
            if (!IsStableMember(member))
                return false;
            receiver = CompletedTaskAccess.Unwrap(read.Expression);
        }
        if (receiver is not IdentifierNameSyntax element)
            return false;
        return model.GetSymbolInfo(element).Symbol switch
        {
            IParameterSymbol parameter => IsLambdaElement(access, parameter, member, model),
            ILocalSymbol local => IsForEachElement(access, local, member, model),
            _ => false
        };
    }

    /// <summary>The parameter of an eager LINQ lambda over X, as in <c>X.ToDictionary(t => t.Name, t => t.Task.Result)</c>.</summary>
    private static bool IsLambdaElement(SyntaxNode access, IParameterSymbol parameter, ISymbol? member, SemanticModel model)
    {
        if (parameter.Ordinal != 0 || parameter.DeclaringSyntaxReferences.Length != 1 ||
            parameter.ContainingSymbol is not IMethodSymbol { MethodKind: MethodKind.AnonymousFunction } ||
            parameter.DeclaringSyntaxReferences[0].GetSyntax().Parent?.FirstAncestorOrSelf<AnonymousFunctionExpressionSyntax>()
                is not { Parent: ArgumentSyntax { NameColon: null } argument } lambda ||
            argument.Parent?.Parent is not InvocationExpressionSyntax { Expression: MemberAccessExpressionSyntax source } call ||
            !EntersFromBody(access, lambda) ||
            MayChange(lambda, access, parameter, model) ||
            !PassesSourceElement(call, argument, model) || !IsConsumedEagerly(call, model) ||
            !IsMaterializedLocal(source.Expression, model, out var collection))
            return false;
        var anchor = CompletedTaskAccess.EnclosingBlockStatement(call.FirstAncestorOrSelf<StatementSyntax>());
        return anchor != null && !call.Ancestors().TakeWhile(node => node != anchor).Any(IsDeferredBody) &&
               HasPrecedingWhenAll(anchor, collection, member, model);
    }

    /// <summary>A <c>foreach</c> variable over X, or a deconstructed tuple element of one.</summary>
    private static bool IsForEachElement(SyntaxNode access, ILocalSymbol local, ISymbol? member, SemanticModel model)
    {
        if (local.DeclaringSyntaxReferences.Length != 1)
            return false;
        var declaration = local.DeclaringSyntaxReferences[0].GetSyntax();
        CommonForEachStatementSyntax loop;
        if (declaration is ForEachStatementSyntax simple)
            loop = simple;
        else if (member == null && declaration is SingleVariableDesignationSyntax designation &&
                 designation.FirstAncestorOrSelf<ForEachVariableStatementSyntax>() is { } deconstruction &&
                 TupleElement(deconstruction, designation, model) is { } bound)
        {
            loop = deconstruction;
            member = bound;
        }
        else
            return false;
        if (!loop.Statement.Span.Contains(access.Span) || !EntersFromBody(access, loop.Statement) ||
            MayChange(loop.Statement, access, local, model) ||
            !IsMaterializedLocal(loop.Expression, model, out var collection))
            return false;
        var anchor = CompletedTaskAccess.EnclosingBlockStatement(loop);
        return anchor != null && HasPrecedingWhenAll(anchor, collection, member, model);
    }

    /// <summary>The tuple field a top-level deconstruction variable binds, as in <c>foreach (var (name, task) in X)</c>.</summary>
    private static IFieldSymbol? TupleElement(
        ForEachVariableStatementSyntax loop, SingleVariableDesignationSyntax designation, SemanticModel model)
    {
        var index = loop.Variable switch
        {
            DeclarationExpressionSyntax { Designation: ParenthesizedVariableDesignationSyntax list } =>
                list.Variables.IndexOf(designation),
            TupleExpressionSyntax tuple => tuple.Arguments.IndexOf(argument =>
                argument.Expression is DeclarationExpressionSyntax { Designation: var single } && single == designation),
            _ => -1
        };
        return index >= 0 && model.GetForEachStatementInfo(loop).ElementType is INamedTypeSymbol { IsTupleType: true } type &&
               index < type.TupleElements.Length
            ? type.TupleElements[index] : null;
    }

    /// <summary>
    /// Walks back from the statement that reads X. The first statement that mentions X must
    /// be the awaited WhenAll over the same elements; any other mention could change them.
    /// </summary>
    private static bool HasPrecedingWhenAll(StatementSyntax anchor, ILocalSymbol collection, ISymbol? member, SemanticModel model)
    {
        if (anchor.Parent is not BlockSyntax block || References(anchor, collection, model) != 1 ||
            MayEscape(collection, model))
            return false;
        for (var index = block.Statements.IndexOf(anchor) - 1; index >= 0; index--)
        {
            var statement = block.Statements[index];
            // A goto from before the await can land on a label after it.
            if (statement is LabeledStatementSyntax)
                return false;
            if (statement is ExpressionStatementSyntax { Expression: var expression } &&
                CompletedTaskAccess.AwaitedCombinator(expression, "WhenAll", model) is { ArgumentList.Arguments: [var argument] } &&
                AwaitsElements(argument.Expression, collection, member, model))
                return true;
            if (References(statement, collection, model) > 0)
                return false;
        }
        return false;
    }

    /// <summary><c>X</c>, or <c>X.Select(p => p.Member)</c>, optionally materialized with ToArray/ToList.</summary>
    private static bool AwaitsElements(ExpressionSyntax argument, ILocalSymbol collection, ISymbol? member, SemanticModel model)
    {
        argument = CompletedTaskAccess.Unwrap(argument);
        if (argument is InvocationExpressionSyntax { ArgumentList.Arguments.Count: 0, Expression: MemberAccessExpressionSyntax materialize } copy &&
            IsEnumerableMethod(copy, model, "ToArray", "ToList"))
            argument = CompletedTaskAccess.Unwrap(materialize.Expression);
        if (IsLocal(argument, collection, model))
            return member == null;
        if (argument is not InvocationExpressionSyntax
            {
                Expression: MemberAccessExpressionSyntax source,
                ArgumentList.Arguments: [{ Expression: var selector }]
            } select ||
            !IsEnumerableMethod(select, model, "Select") || !IsLocal(source.Expression, collection, model))
            return false;
        var (parameter, body) = selector switch
        {
            SimpleLambdaExpressionSyntax lambda => (lambda.Parameter, lambda.ExpressionBody),
            ParenthesizedLambdaExpressionSyntax { ParameterList.Parameters: [var single] } lambda => (single, lambda.ExpressionBody),
            _ => (null, null)
        };
        return parameter != null && body != null &&
               CompletedTaskAccess.Unwrap(body) is MemberAccessExpressionSyntax { RawKind: (int)SyntaxKind.SimpleMemberAccessExpression } projected &&
               CompletedTaskAccess.Unwrap(projected.Expression) is IdentifierNameSyntax projectedElement &&
               SymbolEqualityComparer.Default.Equals(model.GetSymbolInfo(projectedElement).Symbol, model.GetDeclaredSymbol(parameter)) &&
               SameMember(model.GetSymbolInfo(projected.Name).Symbol, member);
    }

    private static bool SameMember(ISymbol? projected, ISymbol? read)
    {
        if (projected == null || read == null)
            return false;
        // Tuple element names can differ between equivalent tuple types; positions cannot.
        if (projected is IFieldSymbol { ContainingType.IsTupleType: true } left &&
            read is IFieldSymbol { ContainingType.IsTupleType: true } right)
            return (left.CorrespondingTupleField ?? left).Name == (right.CorrespondingTupleField ?? right).Name;
        return SymbolEqualityComparer.Default.Equals(projected, read);
    }

    /// <summary>A member that cannot point at a different task after WhenAll observed it.</summary>
    private static bool IsStableMember(ISymbol? member) => member switch
    {
        // Elements of a tuple collection are copied out; only X itself could change them.
        IFieldSymbol field => field.ContainingType.IsTupleType || field.IsReadOnly,
        IPropertySymbol property => TaskReceiverPath.IsImmutableAutoProperty(property),
        _ => false
    };

    private static bool IsMaterializedLocal(ExpressionSyntax expression, SemanticModel model, out ILocalSymbol collection)
    {
        collection = null!;
        if (CompletedTaskAccess.Unwrap(expression) is not IdentifierNameSyntax name ||
            model.GetSymbolInfo(name).Symbol is not ILocalSymbol local ||
            !(local.Type is IArrayTypeSymbol || IsFrameworkList(local.Type)) ||
            local.DeclaringSyntaxReferences.FirstOrDefault()?.GetSyntax() is not VariableDeclaratorSyntax
            {
                Initializer.Value: var initializer
            } || !IsFreshCollection(initializer, model))
            return false;
        collection = local;
        return true;
    }

    /// <summary>
    /// A collection created by its declaration, so no other reference can already hold it. An
    /// object creation must construct exactly the framework List&lt;T&gt;: a derived list declared
    /// as List&lt;T&gt; runs its own constructor, which can publish 'this'.
    /// </summary>
    private static bool IsFreshCollection(ExpressionSyntax initializer, SemanticModel model) =>
        CompletedTaskAccess.Unwrap(initializer) switch
        {
            BaseObjectCreationExpressionSyntax creation =>
                model.GetSymbolInfo(creation).Symbol is IMethodSymbol { MethodKind: MethodKind.Constructor } constructor &&
                IsFrameworkList(constructor.ContainingType),
            ArrayCreationExpressionSyntax or ImplicitArrayCreationExpressionSyntax or CollectionExpressionSyntax => true,
            InvocationExpressionSyntax call => IsEnumerableMethod(call, model, "ToList", "ToArray"),
            _ => false
        };

    /// <summary>System.Collections.Generic.List&lt;T&gt; from the framework, not a derived or same-named source type.</summary>
    private static bool IsFrameworkList(ITypeSymbol type) =>
        type.OriginalDefinition.ToDisplayString() == "System.Collections.Generic.List<T>" &&
        type.Locations.All(location => location.IsInMetadata);

    /// <summary>
    /// The lambda's parameter is a source element: the delegate is <c>(TSource)</c> or
    /// <c>(TSource, int index)</c>. Unseeded Aggregate's first parameter also has type TSource,
    /// but after the first step it is the previous callback result.
    /// </summary>
    private static bool PassesSourceElement(InvocationExpressionSyntax call, ArgumentSyntax argument, SemanticModel model)
    {
        if (model.GetSymbolInfo(call).Symbol is not IMethodSymbol { ReducedFrom: { } extension } ||
            extension.ContainingType.ToDisplayString() != "System.Linq.Enumerable")
            return false;
        var definition = extension.OriginalDefinition;
        var index = call.ArgumentList.Arguments.IndexOf(argument) + 1;
        return index < definition.Parameters.Length &&
               definition.Parameters[0].Type is INamedTypeSymbol { TypeArguments: [var element] } &&
               definition.Parameters[index].Type is INamedTypeSymbol { DelegateInvokeMethod.Parameters: var parameters } &&
               parameters.Length is 1 or 2 && SymbolEqualityComparer.Default.Equals(parameters[0].Type, element) &&
               (parameters.Length == 1 || parameters[1].Type.SpecialType == SpecialType.System_Int32);
    }

    /// <summary>
    /// The lambda runs before the statement ends: the call is eager, or a deferred result is
    /// immediately consumed by further Enumerable calls that end in an eager one.
    /// </summary>
    private static bool IsConsumedEagerly(InvocationExpressionSyntax call, SemanticModel model)
    {
        var current = call;
        while (model.GetTypeInfo(current).Type?.OriginalDefinition.ToDisplayString() is
               "System.Collections.Generic.IEnumerable<T>" or "System.Linq.IOrderedEnumerable<TElement>")
        {
            if (current.Parent is not MemberAccessExpressionSyntax { Parent: InvocationExpressionSyntax next } link ||
                link.Expression != current || !IsEnumerableMethod(next, model))
                return false;
            current = next;
        }
        return true;
    }

    private static bool IsEnumerableMethod(InvocationExpressionSyntax call, SemanticModel model, params string[] names) =>
        model.GetSymbolInfo(call).Symbol is IMethodSymbol { ReducedFrom: { } extension } &&
        extension.ContainingType.ToDisplayString() == "System.Linq.Enumerable" &&
        (names.Length == 0 || names.Contains(extension.Name));

    private static bool IsLocal(ExpressionSyntax expression, ILocalSymbol local, SemanticModel model) =>
        CompletedTaskAccess.Unwrap(expression) is IdentifierNameSyntax name &&
        SymbolEqualityComparer.Default.Equals(model.GetSymbolInfo(name).Symbol, local);

    private static int References(SyntaxNode node, ILocalSymbol local, SemanticModel model) =>
        node.DescendantNodesAndSelf().OfType<IdentifierNameSyntax>()
            .Count(name => SymbolEqualityComparer.Default.Equals(model.GetSymbolInfo(name).Symbol, local));

    /// <summary>
    /// X may change without being named: a lambda or local function captures it, or another
    /// reference was taken (alias, view, argument, return). Member calls that cannot hand out X,
    /// indexing, foreach and the awaited WhenAll argument use X in place.
    /// </summary>
    private static bool MayEscape(ILocalSymbol local, SemanticModel model)
    {
        var scope = local.DeclaringSyntaxReferences.FirstOrDefault()?.GetSyntax()
            .Ancestors().FirstOrDefault(PerformanceFindingContext.IsFunction);
        return scope == null || scope.DescendantNodes().OfType<IdentifierNameSyntax>().Any(name =>
            SymbolEqualityComparer.Default.Equals(model.GetSymbolInfo(name).Symbol, local) &&
            (name.Ancestors().TakeWhile(node => node != scope).Any(IsDeferredBody) || !IsInPlaceUse(name, model)));
    }

    private static bool IsInPlaceUse(IdentifierNameSyntax name, SemanticModel model) => name.Parent switch
    {
        MemberAccessExpressionSyntax member => member.Expression == name && IsInPlaceMember(member, model),
        ElementAccessExpressionSyntax element => element.Expression == name && element.Parent is not RefExpressionSyntax,
        CommonForEachStatementSyntax loop => loop.Expression == name,
        ArgumentSyntax { RefKindKeyword.RawKind: (int)SyntaxKind.None, Parent.Parent: InvocationExpressionSyntax call } =>
            model.GetSymbolInfo(call).Symbol is IMethodSymbol { Name: "WhenAll" } method &&
            method.ContainingType.ToDisplayString() == "System.Threading.Tasks.Task",
        _ => false
    };

    // Allowlists, not blocklists: a LINQ operator may return its source unchanged (AsEnumerable,
    // Cast, OfType, and DefaultIfEmpty on a nonempty array in .NET 10), so only operations known
    // to return a scalar, an element, a fresh copy or a private iterator count as in-place uses.
    private static readonly HashSet<string> InPlaceEnumerableMethods = new(StringComparer.Ordinal)
    {
        "Select", "Where", "ToList", "ToArray", "ToDictionary", "ToHashSet", "ToLookup",
        "Count", "LongCount", "Any", "All", "Contains", "Sum", "Min", "Max", "Average", "MinBy", "MaxBy",
        "First", "FirstOrDefault", "Last", "LastOrDefault", "Single", "SingleOrDefault",
        "ElementAt", "ElementAtOrDefault", "SequenceEqual"
    };

    private static readonly HashSet<string> InPlaceListMembers = new(StringComparer.Ordinal)
    {
        "Add", "AddRange", "Insert", "InsertRange", "Remove", "RemoveAt", "RemoveAll", "RemoveRange", "Clear",
        "Count", "Capacity", "Contains", "IndexOf", "LastIndexOf", "Exists", "TrueForAll",
        "Find", "FindIndex", "FindLast", "FindLastIndex", "FindAll", "ConvertAll", "GetRange",
        "ToArray", "CopyTo", "Sort", "Reverse", "ForEach", "EnsureCapacity", "TrimExcess"
    };

    private static readonly HashSet<string> InPlaceArrayMembers = new(StringComparer.Ordinal)
    {
        "Length", "LongLength", "Rank", "GetLength", "GetLongLength", "CopyTo"
    };

    /// <summary>
    /// An allowlisted List/array member or Enumerable operator whose result cannot be X or its
    /// storage. Method groups are rejected because they can run later.
    /// </summary>
    private static bool IsInPlaceMember(MemberAccessExpressionSyntax member, SemanticModel model)
    {
        var symbol = model.GetSymbolInfo(member).Symbol;
        if (symbol is IMethodSymbol && (member.Parent is not InvocationExpressionSyntax call || call.Expression != member))
            return false;
        if (symbol is IMethodSymbol { ReducedFrom: { } extension })
            return extension.ContainingType.ToDisplayString() == "System.Linq.Enumerable" &&
                   InPlaceEnumerableMethods.Contains(extension.Name);
        if (symbol is not (IMethodSymbol or IPropertySymbol) || symbol.IsStatic)
            return false;
        var type = symbol.ContainingType;
        return type.SpecialType == SpecialType.System_Array ? InPlaceArrayMembers.Contains(symbol.Name) :
            IsFrameworkList(type) && InPlaceListMembers.Contains(symbol.Name);
    }

    private static bool EntersFromBody(SyntaxNode access, SyntaxNode body) =>
        !access.Ancestors().TakeWhile(node => node != body).Any(IsDeferredBody);

    private static bool IsDeferredBody(SyntaxNode node) =>
        node is AnonymousFunctionExpressionSyntax or LocalFunctionStatementSyntax;

    /// <summary>The element variable is aliased, or a write can reach the read (see WriteCanReach).</summary>
    private static bool MayChange(SyntaxNode scope, SyntaxNode access, ISymbol variable, SemanticModel model)
    {
        var path = TaskReceiverPath.ForSymbol(variable);
        return path.RootMayBeAliased(model) || CompletedTaskAccess.WriteCanReach(scope, access, path, model);
    }
}
