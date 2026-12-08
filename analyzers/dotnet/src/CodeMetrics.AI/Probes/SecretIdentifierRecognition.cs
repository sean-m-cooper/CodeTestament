using Microsoft.CodeAnalysis.CSharp.Syntax;

namespace CodeMetrics.AI.Probes;

internal static class SecretIdentifierRecognition
{
    private static readonly string[] Suffixes = ["TokenName", "RecordType", "Name", "Path", "Url", "Protector"];

    public static bool IsIdentifier(string name, string value)
    {
        if (name.EndsWith("Name", StringComparison.OrdinalIgnoreCase) &&
            !value.StartsWith("eyJ", StringComparison.Ordinal) &&
            value.Split('.') is { Length: >= 2 } parts &&
            parts.All(part => part.Length > 0 && part.All(char.IsLetter)))
            return true;
        if (name.EndsWith("Code", StringComparison.OrdinalIgnoreCase) &&
            value.Split('-') is { Length: >= 2 } words &&
            words.All(word => word.Length > 0 && word.All(c => c is >= 'A' and <= 'Z')))
            return true;
        // Require a literal that spells the declaration's descriptive name. A suffix
        // alone never exempts random credentials, JWTs or connection-string payloads.
        if (value.Any(character => !char.IsLetter(character) && character is not ('.' or '-' or '_')))
            return false;
        var terminal = value[(value.LastIndexOf('.') + 1)..];
        var normalizedValue = Normalize(terminal);
        if (Normalize(name) == normalizedValue) return true;
        return Suffixes.Any(suffix => name.EndsWith(suffix, StringComparison.OrdinalIgnoreCase) &&
            Normalize(name[..^suffix.Length]) == normalizedValue);
    }

    private static string Normalize(string text) =>
        new(text.Where(char.IsLetterOrDigit).Select(char.ToUpperInvariant).ToArray());
}
