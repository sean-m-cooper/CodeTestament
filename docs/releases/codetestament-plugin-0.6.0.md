# CodeTestament plugin 0.6.0

The final public plugin selects [codetestament 0.9.11](codetestament-npm-0.9.11.md)
for JS/TS, Python and Rust. The .NET default remains
`CodeTestament.Scorecard@2.5.1`.

Update CodeTestament in your marketplace and reload the host. Existing exact
repository pins still apply. To use the new Python policies, update any older
pin and generate a fresh baseline with Python 3.12 and Node.js 20 or later.
Compare revisions using the same analyzer, ruleset and source selection.

Python adapter 0.27.0 supports all nine dimensions. The mean includes only
scored dimensions. For example, a project without an eligible exception
handler has no Error Handling score. Unresolved async paths remain visible
for review and carry no penalty.

See the [installation guide](../scorecard-skill.md) and
[Python reporting guidance](../../skills/code-scorecard/python.md).
