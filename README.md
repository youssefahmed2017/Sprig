# Sprig

Sprig is a small interpreted language. `lang.py` is the whole implementation: a lexer, a recursive-descent parser, and a tree-walk interpreter. `cli.py` runs a program or prints it with syntax colors. The programs in this repository use the `.sprg` extension.

```sprig
var:String name = "Youssef"
var:Int n = 5

func fact(n):
    if n <= 1:
        return 1
    return n * fact(n - 1)

print(vars"Hello {name}, fact({n}) = {fact(n)}")
```

That program prints `Hello Youssef, fact(5) = 120`.

| File | Role |
| --- | --- |
| `lang.py` | Lexer, parser, interpreter, and builtins |
| `cli.py` | `run` and `highlight` commands |
| `highlight.py` | Token categories and ANSI coloring |
| `example.sprg` | Interactive calculator |
| `demo_highlight.sprg` | Highlighter sample, and a valid program |
| `custom_parser` | Gitlink used by `vars` strings; see Status |

## Status

This tree is the initial commit from 29 July 2026. Sprig is those Python files. There is no package metadata, dependency list, or test suite. `lang.py`, `cli.py`, and `highlight.py` otherwise use the Python standard library.

Running a program depends on `custom_parser`. `lang.py` imports it like this:

```python
from custom_parser import CustomParser
from custom_parser.custom_parser._internal.resolver import resolve_nested
```

A `vars` string is split with `CustomParser.tokenize`. A dotted path such as `users.Yehya.name` is walked with `resolve_nested`.

Git records `custom_parser` as a pointer to commit `cb2af762b43712387cfd07d64765b2653a3cf643` of [custom-parser](https://github.com/youssefahmed2017/custom-parser), and this repository has no `.gitmodules` file. A clone creates an empty `custom_parser/` directory. From that tree, `python3 cli.py` and `python3 lang.py` fail before reading a program:

```text
ImportError: cannot import name 'CustomParser' from 'custom_parser' (unknown location)
```

The pinned custom-parser commit does not provide that interface either. Its `CustomParser` class implements `parse`. Importing the package executes `_internal/parser.py`, which starts with `from tokenizer import extract` and raises `ModuleNotFoundError: No module named 'tokenizer'`. That was checked with the package on `PYTHONPATH`, and with that repository checked out as `custom_parser/`.

`highlight.py` does not import `lang.py`. This works on a fresh clone:

```bash
python3 highlight.py demo_highlight.sprg
```

The calculator session, the `lang.py` demo output, and the snippets below were produced on CPython 3.12 by executing the interpreter with `tokenize` and `resolve_nested` hooked up to the calls `lang.py` makes. A plain `python3 cli.py` from this clone still stops on the import error above.

## Running

`cli.py` is an argparse program whose help text names it `sprig`.

```text
usage: sprig [-h] {run,highlight} ...

positional arguments:
  {run,highlight}
    run            run a Sprig program
    highlight      highlight code
```

```bash
python3 cli.py run example.sprg
python3 cli.py run -c 'print("hi")'
python3 cli.py highlight demo_highlight.sprg
python3 cli.py -h
```

`run` takes a source file, or `-c` / `--code` with the source inline. When both are present, `-c` is the program that runs. With neither, the process exits 2:

```text
sprig run: error: expected a file or -c/--code
```

The path is read as UTF-8. The help text calls the argument a `.sprg` file. A missing path prints `sprig: no such file: <path>` to stderr and exits 1.

`SyntaxError`, `TypeError`, `NameError`, and `ValueError` raised while running are printed to stderr as `sprig: <Error>: <message>`, and the process exits 1. For example, `print(1 / 0)` reports `sprig: ValueError: division by zero`.

`highlight` colors a file or a `-c` string and writes ANSI text to stdout. `python3 highlight.py <file>` colors a file on its own. With no argument, `highlight.py` opens `myapp.sprg`, which is not in this repository. `demo_highlight.sprg` is a valid program as well as a coloring sample: declarations, a recursive factorial, loops, word comparisons, interpolation, and `print(!MAX_SCORE)`, which prints the factorial of 100.

`python3 lang.py` runs the demo embedded at the bottom of `lang.py`. It needs the same `custom_parser` import. When that import succeeds, the demo prints:

```text
HEY
Youssef
10
100
42
3
15
Your score is: 10
Welcome YEHYA Jr.!
```

### example.sprg

```bash
python3 cli.py run example.sprg
```

The calculator prints `=== Sprig Calculator ===` and then loops. Each pass reads three lines from stdin:

- `First number: `
- `Operation (+, -, *, /): `
- `Second number: `

`to_int` converts the numbers. The operation is compared with `=`. The matching arm prints one line, such as `10 + 32 = 42`. A zero divisor prints `Error: cannot divide by zero`. Any other operation text prints `Unknown operation: ` plus that text. `/` on two integers floors, so the inputs `7`, `/`, and `2` print `7 / 2 = 3`.

The loop then reads `Go again? (yes/no): `. It repeats while the answer is exactly `yes`. Any other answer prints `Goodbye!` and the program ends.

Prompts are written with `input`, so in a terminal the answer is typed on the same line as the prompt.

## Syntax

The samples in this section are fragments. Names such as `op`, `a`, and `nums` stand for variables declared earlier.

Blocks are indented, in the same shape as Python. `if`, `elif`, `else`, `while`, `for`, and `func` end their header with `:`. A dedent that lands between indent levels raises `SyntaxError: inconsistent indentation on line <n>`. Blank lines are skipped. `#` comments out the rest of the line. `pass` is an empty statement.

These words are keywords: `var`, `const`, `func`, `if`, `elif`, `else`, `while`, `for`, `in`, `return`, `pass`, `True`, `False`, `GREATER_THAN`, `LESS_THAN`, `GREATER_OR_EQUAL_THAN`, `LESS_OR_EQUAL_THAN`, `EQUAL`, `NOT_EQUAL`, `IS`, `NOT`, `ISNT`.

### Declarations and assignment

```sprig
var:Int score = 10
const:Int MAX_SCORE = 100
score = score + 1
score += 1
```

The form is `var:<Type> <name> = <expr>` or `const:<Type> <name> = <expr>`. Spaces around `:` are allowed. The declared types are `Int`, `Bool`, `String`, `List`, `Dict`, and `VarsString`. The value's runtime type has to match the declaration. Reassigning a `const` raises `TypeError: cannot reassign const '<name>'`.

`name += expr`, `name -= expr`, and `name *= expr` update a variable that already exists. `name !=` with nothing on the right sets an `Int` to its factorial (`4` becomes `24`). A right-hand side on that statement raises `SyntaxError: '!=' takes no right-hand operand`. In an expression, a leading `!` is factorial: `!5` is `120`. A negative factorial raises `ValueError: '!' is undefined for negative numbers`.

### Values and operators

Integer tokens are decimal digits. A negative number is a unary `-` on an expression. `True` and `False` are booleans and print as `True` and `False`. Strings use one pair of matching single or double quotes and stay on one line. The characters between the quotes are kept as written: `print("a\nb")` prints `a\nb`.

Lists are `[1, 2, 3]`. Dicts are `{ "name": "Yehya", "age": 30 }` with string-literal keys. Newlines inside `()`, `[]`, and `{}` are ordinary whitespace.

Tightest binding first: unary `-` and `!`, then `*` `/` `%`, then `+` `-`, then a single comparison. `/` of two integers floors (`7 / 2` is `3`). A zero divisor raises `ValueError: division by zero`. `%` is the integer remainder (`7 % 2` is `1`). `+` joins strings, and `*` repeats a string (`"ab" * 2` is `"abab"`).

| Written as | Meaning |
| --- | --- |
| `<`, `LESS_THAN` | less than |
| `>`, `GREATER_THAN` | greater than |
| `<=`, `LESS_OR_EQUAL_THAN` | less or equal |
| `>=`, `GREATER_OR_EQUAL_THAN` | greater or equal |
| `=`, `EQUAL`, `IS` | equal |
| `NOT_EQUAL`, `ISNT`, `IS NOT`, `NOT =` | not equal |

A comparison is a `Bool`. `if` and `while` honor a `Bool` as that value. Every other type is tested by its contents: `0`, `""`, `[]`, and `{}` are false. An expression holds one comparison, so the comparison's operands are arithmetic expressions.

### `vars` strings

`vars` glued to an opening quote builds an interpolated string. Both quote styles work:

```sprig
print(vars"Your score is: {SCORE}")
print(vars'Welcome {users.Yehya.name}!')
print(vars"{a} + {b} = {a + b}")
print(vars"Hi {missing|friend}")
```

- `{SCORE}` reads a variable in the current scope.
- `{users.Yehya.name}` reads a variable, then walks nested dict keys through `resolve_nested`.
- `{a + b}` and `{fact(n)}` are Sprig expressions.
- `{missing|friend}` uses the text after `|` when the name is missing, a dotted lookup finds nothing, or the expression raises `NameError` or `SyntaxError`. With no default, a missing name raises `NameError: undefined variable: '<name>'`.

The literal's type is `VarsString`, a subclass of `String`, so it can be stored in a `String` variable. `type` on the literal itself returns `VarsString`.

### Control flow

```sprig
if op = "+":
    print(a + b)
elif op = "-":
    print(a - b)
else:
    print("no")

while again = "yes":
    again = input("Go again? (yes/no): ")

for x in nums:
    print(x)
```

`=` in those headers is comparison. `for` walks list items, dict keys, or the characters of a string. `return` leaves a function. A bare `return`, and a function that never returns, both produce an empty result; `print` of that result writes `None`.

### Functions

```sprig
func add(a, b):
    return a + b
```

Parameters are untyped. The call has to pass that many arguments. The body gets its own scope, holding those arguments. A variable declared outside the function is undefined inside it. Calls look up builtins first, then functions defined on the same interpreter. After `func print(x)`, the call `print(5)` still runs the builtin and writes `5`.

### Builtins

| Call | Result |
| --- | --- |
| `print(...)` | Writes each argument separated by spaces, then a newline |
| `input()` / `input(prompt)` | Reads a line and returns a `String`. One argument is the prompt |
| `max(...)` / `min(...)` | The greater or lesser argument. Needs at least one |
| `len(value)` | Length of a string, list, or dict, as an `Int` |
| `type(value)` | The runtime type name as a `String`, such as `Int` |
| `range(stop)` | A `List` of integers, with the same argument patterns as Python's `range` (`stop`, `start, stop`, or `start, stop, step`). Every argument is an `Int` |
| `to_int(value)` | An `Int` |
| `to_string(value)` | A `String` |
| `to_bool(value)` | A `Bool` |

A call is `name(arg, arg)`. `[]` and `{}` are list and dict literals. A dict field is read with a dotted path inside a `vars` string, as in `{user.name}`.
