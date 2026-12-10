using System.Collections.Immutable;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

namespace CodeMetrics.AI.Probes;

/// <summary>
/// A task receiver such as <c>task</c> or <c>view.Run.Task</c> whose value can only change
/// through a write to one of its links in the analysed method. Completion evidence for one
/// read of the path therefore holds for a later read of the same path.
/// </summary>
internal sealed class TaskReceiverPath
{
    private readonly ImmutableArray<ISymbol> links;

    private TaskReceiverPath(ImmutableArray<ISymbol> links) => this.links = links;

    public ISymbol Root => links[0];
    public bool IsSingle => links.Length == 1;

    public static TaskReceiverPath ForSymbol(ISymbol symbol) => new([symbol]);

    public static bool TryCreate(ExpressionSyntax expression, SemanticModel model, out TaskReceiverPath path)
    {
        var builder = ImmutableArray.CreateBuilder<ISymbol>();
        path = null!;
        if (!TryCollect(expression, model, builder))
            return false;
        // A mutating method on a non-readonly struct can reassign 'this', replacing a
        // get-only member without a visible assignment, so intermediate structs must be readonly.
        for (var index = 0; index < builder.Count - 1; index++)
        {
            if (LinkType(builder[index]) is not { } type ||
                !(type.IsReferenceType || type is INamedTypeSymbol { IsValueType: true, IsReadOnly: true }))
                return false;
        }
        path = new TaskReceiverPath(builder.ToImmutable());
        return true;
    }

    public bool Matches(ExpressionSyntax? expression, SemanticModel model) =>
        expression != null && TryCreate(expression, model, out var other) &&
        other.links.SequenceEqual(links, SymbolEqualityComparer.Default);

    public bool Contains(ISymbol? symbol) =>
        symbol != null && links.Any(link => SymbolEqualityComparer.Default.Equals(link, symbol));

    private static bool TryCollect(ExpressionSyntax expression, SemanticModel model, ImmutableArray<ISymbol>.Builder links)
    {
        while (expression is ParenthesizedExpressionSyntax parentheses)
            expression = parentheses.Expression;
        switch (expression)
        {
            case IdentifierNameSyntax name:
                return Add(model.GetSymbolInfo(name).Symbol, isRoot: true, links);
            case MemberAccessExpressionSyntax member when member.IsKind(SyntaxKind.SimpleMemberAccessExpression):
                if (member.Expression is ThisExpressionSyntax)
                    return Add(model.GetSymbolInfo(member.Name).Symbol, isRoot: true, links);
                return TryCollect(member.Expression, model, links) &&
                       Add(model.GetSymbolInfo(member.Name).Symbol, isRoot: false, links);
            default:
                return false;
        }
    }

    private static bool Add(ISymbol? symbol, bool isRoot, ImmutableArray<ISymbol>.Builder links)
    {
        // A mutating method of a non-readonly struct can assign 'this', replacing an instance
        // field or auto-property root without a visible assignment.
        if (isRoot && symbol is IFieldSymbol or IPropertySymbol && !symbol.IsStatic &&
            symbol.ContainingType is { IsValueType: true, IsReadOnly: false })
            return false;
        var trusted = symbol switch
        {
            ILocalSymbol or IParameterSymbol => isRoot,
            IFieldSymbol field => field.IsReadOnly,
            IPropertySymbol property => IsImmutableAutoProperty(property),
            _ => false
        };
        if (trusted)
            links.Add(symbol!);
        return trusted;
    }

    /// <summary>
    /// A get-only or init-only auto-property. Init accessors run only while the object is
    /// being created, so neither form can change on an instance the method already holds.
    /// Custom getters and properties declared outside source are not trusted.
    /// </summary>
    internal static bool IsImmutableAutoProperty(IPropertySymbol property)
    {
        // A derived type may override an overridable auto-property with a computed getter.
        var overridable = (property.IsVirtual || property.IsAbstract || property.IsOverride) &&
                          !property.IsSealed && !property.ContainingType.IsSealed;
        if (property.GetMethod == null || property.IsIndexer || overridable ||
            property.SetMethod is { IsInitOnly: false } ||
            property.DeclaringSyntaxReferences.Length != 1 ||
            !property.ContainingType.GetMembers().OfType<IFieldSymbol>().Any(field =>
                SymbolEqualityComparer.Default.Equals(field.AssociatedSymbol, property)))
            return false;
        return property.DeclaringSyntaxReferences[0].GetSyntax() switch
        {
            // Positional record parameters generate init-only auto-properties.
            ParameterSyntax => true,
            PropertyDeclarationSyntax { ExpressionBody: null, AccessorList: { } accessors } =>
                accessors.Accessors.All(accessor => accessor.Body == null && accessor.ExpressionBody == null),
            _ => false
        };
    }

    private static ITypeSymbol? LinkType(ISymbol symbol) => symbol switch
    {
        ILocalSymbol local => local.Type,
        IParameterSymbol parameter => parameter.Type,
        IFieldSymbol field => field.Type,
        IPropertySymbol property => property.Type,
        _ => null
    };
}
