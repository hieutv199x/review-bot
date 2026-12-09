## Automated review

**Draft. No human has reviewed these findings yet.** This is input to a review, not a review.

**Attention needed: MEDIUM**
- medium-severity findings

### F1 · MEDIUM · Unexposed options that Click builds itself (e.g. help option from `help_option_names=["-?"]`) now emit a deprecation the user cannot act on
`src/click/core.py:3397` · correctness · from llm · verified

```
self._check_name_is_usable(name or "", decls)
```
Before this change an unexposed option whose derived name was not an identifier silently got the name "". Now every such option warns that it will raise TypeError in 9.0. Click's own help option is built unexposed from `help_option_names`, so `["-?"]` or `["/?"]` derives the name `?` and warns on every invocation. The stacklevel walk attributes it to the user's `cli()` call, and the documented migration (pass an explicit name) does not apply to `help_option_names`.

Suggestion: Do not warn for unexposed options whose name is discarded to "" (or at least exempt the auto-generated help option), or give the help option a fixed explicit name such as "help".

### F2 · LOW · Warning text reports a name the option does not actually have
`src/click/core.py:3397` · correctness · from llm · verified

```
self._check_name_is_usable(name or "", decls)
```
On this path the option is returned with the name "", but the warning is formatted with the discarded derived name. `Option(["--0foo"], expose_value=False)` says it "uses '0foo' as its name" while `param.name == ""`. A user checking `param.name` against the message will be misled.

Suggestion: Use a dedicated message for this path, e.g. "no usable name could be derived from {decls}", instead of claiming the option uses the rejected name.

### F3 · LOW · Keyword check on an un-normalized explicit name contradicts the normalization warning
`src/click/core.py:3418` · correctness · from llm · verified

```
self._check_name_is_usable(name, decls)
```
For an explicit name such as `click.option("--x", "True")` or `"None"`, two warnings fire. `_check_name_is_normalized` says Click 9.0 will name the parameter `'true'`. `_check_name_is_usable` then says the name is a Python keyword and will raise TypeError in 9.0. Both cannot hold: once lower-cased, the name is not a keyword, as the docs themselves note for `--True`/`--None`.

Suggestion: Run the keyword/identifier check against the name 9.0 will actually use (`explicit_name.lower()` when an explicit name is given), or skip the keyword warning when the normalization warning already applies.

---
Review knowledge: `kb-c63124a7b9`
Model: claude-fable-5-2 via Claude Code CLI · run `snapshot`
