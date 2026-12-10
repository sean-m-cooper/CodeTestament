# CodeTestament Scorecard 2.4.6

Async/Blocking Usage (`syncOverAsync`) and Error Handling (`syncBlockingCall`) no longer
report task reads that are already provably complete in these shapes:

- `await Task.WhenAll(a, b).ConfigureAwait(false);` followed by `a.Result`. The same
  applies to `await Task.WhenAny(...).ConfigureAwait(...)`.
- A read in a braceless `if`/`else` branch after the await, such as
  `if (a.Result.HasError) throw new X(a.Result.Error);`.
- `await Task.WhenAll(X.Select(p => p.Task))` (or `Task.WhenAll(X)`), followed by
  `X.ToDictionary(t => t.Name, t => t.Task.Result)` or
  `foreach (var (name, task) in X) ... task.Result`. `X` must be a local `List<T>` or
  array created by its own declaration (a derived list declared as `List<T>` does not
  qualify), never aliased, passed on or captured, and
  untouched between the await and the read. Lazy sequences are not trusted.
- Member-chain receivers such as `run.Task` and `view.Run.Task`, when every link is a
  local, a parameter, a readonly field, or a get-only/init-only auto-property. An
  `||` early exit such as `if (view == null || !view.Run.Task.IsCompletedSuccessfully) return ...;`
  qualifies when its branch ends in `return` or `throw`.

Receivers written after the proof, settable/computed/overridable properties, guards
that do not exit, `goto` inside the exit branch or onto a label after the proof,
instance fields of mutable structs, and a WhenAll over a different
collection or member are still reported. So are collections used through any operation
outside an allowlist of copies, scalars and private iterators (for example `AsEnumerable`,
`Cast`, `DefaultIfEmpty` or `SyncRoot`, which can expose the source) or through a method
group, and lambdas whose parameter is not the source element (such as unseeded
`Aggregate`'s accumulator).

These changes also tighten existing proofs:

- A preceding deconstruction assignment such as `(task, other) = (other, task)` now
  invalidates earlier WhenAll evidence.
- A receiver write inside a loop around the read invalidates the proof, even when it
  appears after the read in source.
- `ref` and `in` parameters, `ref` locals, receivers aliased with `ref`/`&`, and
  primary-constructor parameters are no longer trusted as completion roots.

The ruleset is `dotnet-2026-12-10-guarded-task-results`. Regenerate comparison
baselines with the same analyzer version for both revisions.

```sh
dotnet tool update --global CodeTestament.Scorecard --version 2.4.6
```

The CodeTestament plugin still selects 2.4.5 by default until a plugin release adopts
2.4.6. Exact repository pins must be updated separately.
