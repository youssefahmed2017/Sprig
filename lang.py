import math
import re

from custom_parser import CustomParser
from custom_parser.custom_parser._internal.resolver import resolve_nested

IDENT_PATH_RE = re.compile(r'^\w+(\.\w+)*$')

NO_RETURN = object()

BUILTINS = {}


def builtin(name):
    def decorator(fn):
        BUILTINS[name] = fn
        return fn
    return decorator


@builtin("print")
def _print(lang, args):
    print(*(str(a) for a in args))


@builtin("max")
def _max(lang, args):
    if not args:
        raise TypeError("max() needs at least one argument")
    return max(args, key=lambda a: a.value)


@builtin("min")
def _min(lang, args):
    if not args:
        raise TypeError("min() needs at least one argument")
    return min(args, key=lambda a: a.value)


@builtin("input")
def _input(lang, args):
    if len(args) > 1:
        raise TypeError("input() takes at most one argument")
    prompt = str(args[0]) if args else ""
    return String.wrap(input(prompt))


@builtin("to_int")
def _to_int(lang, args):
    if len(args) != 1:
        raise TypeError("int() takes exactly one argument")
    try:
        return Int.wrap(int(args[0].value))
    except (ValueError, TypeError):
        raise TypeError(f"cannot convert to int: {args[0].value!r}")


@builtin("to_string")
def _to_string(lang, args):
    if len(args) != 1:
        raise TypeError("string() takes exactly one argument")
    return String.wrap(str(args[0]))


@builtin("to_bool")
def _to_bool(lang, args):
    if len(args) != 1:
        raise TypeError("bool() takes exactly one argument")
    return Bool.wrap(bool(args[0].value))


@builtin("len")
def _len(lang, args):
    if len(args) != 1:
        raise TypeError("len() takes exactly one argument")
    try:
        return Int.wrap(len(args[0].value))
    except TypeError:
        raise TypeError(f"object of type '{type(args[0]).__name__}' has no len()")


@builtin("type")
def _type(lang, args):
    if len(args) != 1:
        raise TypeError("type() takes exactly one argument")
    return String.wrap(type(args[0]).__name__)


@builtin("range")
def _range(lang, args):
    if not args or len(args) > 3:
        raise TypeError("range() takes 1 to 3 arguments")
    if not all(isinstance(a, Int) for a in args):
        raise TypeError("range() arguments must be Int")
    bounds = [a.value for a in args]
    return List.wrap(list(range(*bounds)))


class LangType:
    def __init__(self, raw):
        self.value = self._coerce(raw)

    def _coerce(self, raw):
        raise NotImplementedError

    def __str__(self):
        return str(self.value)

    def __repr__(self):
        return f"{type(self).__name__}({self.value!r})"

    @classmethod
    def wrap(cls, value):
        obj = cls.__new__(cls)
        obj.value = value
        return obj


class Int(LangType):
    def _coerce(self, raw):
        try:
            return int(raw)
        except ValueError:
            raise TypeError(f"expected int, got {raw!r}")

    def __add__(self, other):
        return Int(self.value + other.value)

    def __sub__(self, other):
        return Int(self.value - other.value)

    def __mul__(self, other):
        return Int(self.value * other.value)


class Bool(LangType):
    def _coerce(self, raw):
        if raw in ("True", "False"):
            return raw == "True"
        raise TypeError(f"expected bool, got {raw!r}")

    def __str__(self):
        return "True" if self.value else "False"


class String(LangType):
    def _coerce(self, raw):
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
            return raw[1:-1]
        raise TypeError(f"expected string, got {raw!r}")


class VarsString(String):
    def __init__(self, text, scope, lang):
        self.scope = scope
        self.lang = lang
        self.value = self._interpolate(text)

    def _interpolate(self, text):
        parts = []

        for typ, val in self.lang.parser.tokenize(text):
            if typ == "text":
                parts.append(val)
                continue

            expr, has_default, default = val.partition("|")
            expr = expr.strip()

            if IDENT_PATH_RE.match(expr):
                base, _, path = expr.partition(".")
                if base in self.scope:
                    value = self.scope[base].value
                    if path:
                        value = resolve_nested(value, path)
                    fallback = default if has_default else "{" + val + "}"
                    parts.append(str(value) if value is not None else fallback)
                    continue
                if has_default:
                    parts.append(default)
                    continue
                raise NameError(f"undefined variable: {base!r}")

            try:
                resolved = self.lang.eval_expr_text(expr, self.scope)
            except (NameError, SyntaxError):
                if has_default:
                    parts.append(default)
                    continue
                raise NameError(f"undefined variable: {expr!r}")
            parts.append(str(resolved))

        return "".join(parts)


class Dict(LangType):
    def _coerce(self, raw):
        raise TypeError("Dict must be built from a {...} literal")


class List(LangType):
    def _coerce(self, raw):
        raise TypeError("List must be built from a [...] literal")


TYPES = {
    "Int": Int,
    "Bool": Bool,
    "String": String,
    "VarsString": VarsString,
    "Dict": Dict,
    "List": List,
}


class Func:
    def __init__(self, name, params, body):
        self.name = name
        self.params = params
        self.body = body


class Scope(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.consts = set()
        self.types = {}


# ============================================================
# Lexer — reads the source one character at a time and emits
# a flat token stream (INDENT/DEDENT/NEWLINE like Python's own
# tokenizer, so blocks fall out of indentation naturally).
# ============================================================

KEYWORDS = {
    "var": "VAR", "const": "CONST", "func": "FUNC",
    "if": "IF", "elif": "ELIF", "else": "ELSE", "while": "WHILE",
    "for": "FOR", "in": "IN",
    "return": "RETURN", "pass": "PASS",
    "True": "TRUE", "False": "FALSE",
    "GREATER_THAN": "GREATER_THAN", "LESS_THAN": "LESS_THAN",
    "GREATER_OR_EQUAL_THAN": "GREATER_OR_EQUAL_THAN",
    "LESS_OR_EQUAL_THAN": "LESS_OR_EQUAL_THAN",
    "EQUAL": "EQUAL", "NOT_EQUAL": "NOT_EQUAL",
    "IS": "IS", "NOT": "NOT", "ISNT": "ISNT",
}

TWO_CHAR_OPS = {"+=", "-=", "*=", "!=", ">=", "<="}
ONE_CHAR_OPS = set("+-*/%=<>!(){}[],:.")


class Token:
    __slots__ = ("kind", "value", "line")

    def __init__(self, kind, value, line):
        self.kind = kind
        self.value = value
        self.line = line

    def __repr__(self):
        return f"Token({self.kind}, {self.value!r})"


class Lexer:
    def __init__(self, text):
        self.text = text
        self.i = 0
        self.line = 1
        self.tokens = []
        self.indent_stack = [0]
        self.paren_depth = 0

    def tokenize(self):
        while True:
            self._consume_line_start()
            if self.i >= len(self.text):
                break
            self._tokenize_line()

        while len(self.indent_stack) > 1:
            self.indent_stack.pop()
            self._emit("DEDENT", "")
        self._emit("EOF", "")
        return self.tokens

    def _emit(self, kind, value):
        self.tokens.append(Token(kind, value, self.line))

    def _consume_line_start(self):
        while True:
            start = self.i
            while self.i < len(self.text) and self.text[self.i] in " \t":
                self.i += 1
            indent = self.i - start

            if self.i >= len(self.text):
                return

            if self.text[self.i] == "\n":
                self.i += 1
                self.line += 1
                continue

            if self.text[self.i] == "#":
                while self.i < len(self.text) and self.text[self.i] != "\n":
                    self.i += 1
                continue

            if indent > self.indent_stack[-1]:
                self.indent_stack.append(indent)
                self._emit("INDENT", indent)
            else:
                while indent < self.indent_stack[-1]:
                    self.indent_stack.pop()
                    self._emit("DEDENT", "")
                if indent != self.indent_stack[-1]:
                    raise SyntaxError(f"inconsistent indentation on line {self.line}")
            return

    def _tokenize_line(self):
        while self.i < len(self.text):
            ch = self.text[self.i]

            if ch == "\n":
                self.i += 1
                if self.paren_depth > 0:
                    self.line += 1
                    continue
                self._emit("NEWLINE", "\n")
                self.line += 1
                return

            if ch in " \t":
                self.i += 1
                continue

            if ch == "#":
                while self.i < len(self.text) and self.text[self.i] != "\n":
                    self.i += 1
                continue

            if ch in "\"'":
                self._read_string()
                continue

            if ch.isdigit():
                self._read_number()
                continue

            if ch.isalpha() or ch == "_":
                self._read_word()
                continue

            self._read_operator()

        self._emit("NEWLINE", "")

    def _read_string_body(self):
        quote = self.text[self.i]
        self.i += 1
        start = self.i
        while self.i < len(self.text) and self.text[self.i] != quote:
            if self.text[self.i] == "\n":
                raise SyntaxError(f"unterminated string on line {self.line}")
            self.i += 1
        if self.i >= len(self.text):
            raise SyntaxError(f"unterminated string starting on line {self.line}")
        value = self.text[start:self.i]
        self.i += 1
        return value

    def _read_string(self):
        self._emit("STRING", self._read_string_body())

    def _read_number(self):
        start = self.i
        while self.i < len(self.text) and self.text[self.i].isdigit():
            self.i += 1
        self._emit("INT", self.text[start:self.i])

    def _read_word(self):
        start = self.i
        while self.i < len(self.text) and (self.text[self.i].isalnum() or self.text[self.i] == "_"):
            self.i += 1
        word = self.text[start:self.i]

        if word == "vars" and self.i < len(self.text) and self.text[self.i] in "\"'":
            self._emit("VARS_STRING", self._read_string_body())
            return

        self._emit(KEYWORDS.get(word, "NAME"), word)

    def _read_operator(self):
        two = self.text[self.i:self.i + 2]
        if two in TWO_CHAR_OPS:
            self._emit(two, two)
            self.i += 2
            return

        ch = self.text[self.i]
        if ch in ONE_CHAR_OPS:
            if ch in "([{":
                self.paren_depth += 1
            elif ch in ")]}":
                self.paren_depth -= 1
            self._emit(ch, ch)
            self.i += 1
            return

        raise SyntaxError(f"unexpected character {ch!r} on line {self.line}")


# ============================================================
# AST nodes
# ============================================================

class Program:
    def __init__(self, stmts):
        self.stmts = stmts


class VarDecl:
    def __init__(self, name, type_name, value, const):
        self.name = name
        self.type_name = type_name
        self.value = value
        self.const = const


class Assign:
    def __init__(self, name, value):
        self.name = name
        self.value = value


class CompoundAssign:
    def __init__(self, name, op, value):
        self.name = name
        self.op = op
        self.value = value


class FuncDef:
    def __init__(self, name, params, body):
        self.name = name
        self.params = params
        self.body = body


class If:
    def __init__(self, branches, else_body):
        self.branches = branches
        self.else_body = else_body


class While:
    def __init__(self, cond, body):
        self.cond = cond
        self.body = body


class For:
    def __init__(self, var_name, iterable, body):
        self.var_name = var_name
        self.iterable = iterable
        self.body = body


class Return:
    def __init__(self, value):
        self.value = value


class Pass:
    pass


class ExprStmt:
    def __init__(self, expr):
        self.expr = expr


class IntLit:
    def __init__(self, text):
        self.text = text


class StringLit:
    def __init__(self, text):
        self.text = text


class VarsStringLit:
    def __init__(self, text):
        self.text = text


class BoolLit:
    def __init__(self, value):
        self.value = value


class Name:
    def __init__(self, name):
        self.name = name


class BinOp:
    def __init__(self, left, op, right):
        self.left = left
        self.op = op
        self.right = right


class Compare:
    def __init__(self, left, op, right):
        self.left = left
        self.op = op
        self.right = right


class Neg:
    def __init__(self, operand):
        self.operand = operand


class Factorial:
    def __init__(self, operand):
        self.operand = operand


class Call:
    def __init__(self, name, args):
        self.name = name
        self.args = args


class DictLit:
    def __init__(self, pairs):
        self.pairs = pairs


class ListLit:
    def __init__(self, items):
        self.items = items


# ============================================================
# Parser — recursive descent over the token stream, builds an
# AST. No regex, no string scanning; precedence is expressed
# structurally (comparison < +/- < * // < unary).
# ============================================================

COMPARE_SIMPLE = {
    "GREATER_THAN": ">", "LESS_THAN": "<",
    "GREATER_OR_EQUAL_THAN": ">=", "LESS_OR_EQUAL_THAN": "<=",
    "EQUAL": "=", "NOT_EQUAL": "!=", "ISNT": "!=",
    ">=": ">=", "<=": "<=", ">": ">", "<": "<", "=": "=",
}


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self, offset=0):
        return self.tokens[self.pos + offset]

    def advance(self):
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def check(self, kind):
        return self.peek().kind == kind

    def expect(self, kind):
        if not self.check(kind):
            tok = self.peek()
            raise SyntaxError(f"expected {kind}, got {tok.kind} ({tok.value!r}) on line {tok.line}")
        return self.advance()

    def _skip_newlines(self):
        while self.check("NEWLINE"):
            self.advance()

    def parse_program(self):
        stmts = []
        self._skip_newlines()
        while not self.check("EOF"):
            stmts.append(self.parse_statement())
            self._skip_newlines()
        return Program(stmts)

    def parse_block(self):
        self.expect("NEWLINE")
        self.expect("INDENT")
        stmts = []
        self._skip_newlines()
        while not self.check("DEDENT"):
            stmts.append(self.parse_statement())
            self._skip_newlines()
        self.expect("DEDENT")
        return stmts

    def parse_statement(self):
        kind = self.peek().kind
        if kind == "VAR":
            return self.parse_var_decl(const=False)
        if kind == "CONST":
            return self.parse_var_decl(const=True)
        if kind == "FUNC":
            return self.parse_func_def()
        if kind == "IF":
            return self.parse_if()
        if kind == "WHILE":
            return self.parse_while()
        if kind == "FOR":
            return self.parse_for()
        if kind == "RETURN":
            return self.parse_return()
        if kind == "PASS":
            self.advance()
            self.expect("NEWLINE")
            return Pass()
        if kind == "NAME":
            return self.parse_name_statement()
        tok = self.peek()
        raise SyntaxError(f"unexpected token {tok.kind} ({tok.value!r}) on line {tok.line}")

    def parse_var_decl(self, const):
        self.advance()
        self.expect(":")
        type_tok = self.expect("NAME")
        name_tok = self.expect("NAME")
        self.expect("=")
        value = self.parse_expr()
        self.expect("NEWLINE")
        return VarDecl(name_tok.value, type_tok.value, value, const)

    def parse_func_def(self):
        self.advance()
        name_tok = self.expect("NAME")
        self.expect("(")
        params = []
        if not self.check(")"):
            params.append(self.expect("NAME").value)
            while self.check(","):
                self.advance()
                params.append(self.expect("NAME").value)
        self.expect(")")
        self.expect(":")
        body = self.parse_block()
        return FuncDef(name_tok.value, params, body)

    def parse_if(self):
        self.advance()
        cond = self.parse_expr()
        self.expect(":")
        body = self.parse_block()
        branches = [(cond, body)]

        while self.check("ELIF"):
            self.advance()
            c = self.parse_expr()
            self.expect(":")
            b = self.parse_block()
            branches.append((c, b))

        else_body = None
        if self.check("ELSE"):
            self.advance()
            self.expect(":")
            else_body = self.parse_block()

        return If(branches, else_body)

    def parse_while(self):
        self.advance()
        cond = self.parse_expr()
        self.expect(":")
        body = self.parse_block()
        return While(cond, body)

    def parse_for(self):
        self.advance()
        var_name = self.expect("NAME").value
        self.expect("IN")
        iterable = self.parse_expr()
        self.expect(":")
        body = self.parse_block()
        return For(var_name, iterable, body)

    def parse_return(self):
        self.advance()
        if self.check("NEWLINE"):
            self.advance()
            return Return(None)
        value = self.parse_expr()
        self.expect("NEWLINE")
        return Return(value)

    def parse_name_statement(self):
        name_tok = self.advance()
        kind = self.peek().kind

        if kind == "=":
            self.advance()
            value = self.parse_expr()
            self.expect("NEWLINE")
            return Assign(name_tok.value, value)

        if kind in ("+=", "-=", "*="):
            op = self.advance().kind
            value = self.parse_expr()
            self.expect("NEWLINE")
            return CompoundAssign(name_tok.value, op, value)

        if kind == "!=":
            self.advance()
            if not self.check("NEWLINE"):
                raise SyntaxError(f"'!=' takes no right-hand operand (line {self.peek().line})")
            self.advance()
            return CompoundAssign(name_tok.value, "!=", None)

        if kind == "(":
            call = self.parse_call(name_tok.value)
            self.expect("NEWLINE")
            return ExprStmt(call)

        tok = self.peek()
        raise SyntaxError(f"unexpected token after {name_tok.value!r}: {tok.kind} on line {tok.line}")

    # ---- expressions (precedence, low to high) ----

    def parse_expr(self):
        return self.parse_comparison()

    def parse_comparison(self):
        left = self.parse_arith()
        op = self._match_compare_op()
        if op is not None:
            right = self.parse_arith()
            return Compare(left, op, right)
        return left

    def _match_compare_op(self):
        kind = self.peek().kind
        if kind in COMPARE_SIMPLE:
            self.advance()
            return COMPARE_SIMPLE[kind]
        if kind == "IS":
            if self.peek(1).kind == "NOT":
                self.advance()
                self.advance()
                return "!="
            self.advance()
            return "="
        if kind == "NOT" and self.peek(1).kind == "=":
            self.advance()
            self.advance()
            return "!="
        return None

    def parse_arith(self):
        left = self.parse_term()
        while self.peek().kind in ("+", "-"):
            op = self.advance().kind
            right = self.parse_term()
            left = BinOp(left, op, right)
        return left

    def parse_term(self):
        left = self.parse_factor()
        while self.peek().kind in ("*", "/", "%"):
            op = self.advance().kind
            right = self.parse_factor()
            left = BinOp(left, op, right)
        return left

    def parse_factor(self):
        if self.check("!"):
            self.advance()
            return Factorial(self.parse_factor())
        if self.check("-"):
            self.advance()
            return Neg(self.parse_factor())
        return self.parse_primary()

    def parse_primary(self):
        tok = self.peek()

        if tok.kind == "INT":
            self.advance()
            return IntLit(tok.value)
        if tok.kind == "STRING":
            self.advance()
            return StringLit(tok.value)
        if tok.kind == "VARS_STRING":
            self.advance()
            return VarsStringLit(tok.value)
        if tok.kind == "TRUE":
            self.advance()
            return BoolLit(True)
        if tok.kind == "FALSE":
            self.advance()
            return BoolLit(False)
        if tok.kind == "{":
            return self.parse_dict_lit()
        if tok.kind == "[":
            return self.parse_list_lit()
        if tok.kind == "(":
            self.advance()
            expr = self.parse_expr()
            self.expect(")")
            return expr
        if tok.kind == "NAME":
            self.advance()
            if self.check("("):
                return self.parse_call(tok.value)
            return Name(tok.value)

        raise SyntaxError(f"unexpected token {tok.kind} ({tok.value!r}) on line {tok.line}")

    def parse_call(self, name):
        self.expect("(")
        args = []
        if not self.check(")"):
            args.append(self.parse_expr())
            while self.check(","):
                self.advance()
                args.append(self.parse_expr())
        self.expect(")")
        return Call(name, args)

    def parse_dict_lit(self):
        self.expect("{")
        pairs = []
        if not self.check("}"):
            pairs.append(self._parse_dict_pair())
            while self.check(","):
                self.advance()
                pairs.append(self._parse_dict_pair())
        self.expect("}")
        return DictLit(pairs)

    def _parse_dict_pair(self):
        key_tok = self.expect("STRING")
        self.expect(":")
        value = self.parse_expr()
        return key_tok.value, value

    def parse_list_lit(self):
        self.expect("[")
        items = []
        if not self.check("]"):
            items.append(self.parse_expr())
            while self.check(","):
                self.advance()
                items.append(self.parse_expr())
        self.expect("]")
        return ListLit(items)


# ============================================================
# Interpreter — walks the AST, evaluating against a Scope.
# ============================================================

class Lang:
    def __init__(self):
        self.parser = CustomParser()
        self.vars = Scope()
        self.funcs = {}

    def parse(self, text):
        tokens = Lexer(text).tokenize()
        program = Parser(tokens).parse_program()
        result = self.exec_block(program.stmts, self.vars)
        return None if result is NO_RETURN else result

    def eval_expr_text(self, text, scope):
        tokens = Lexer(text).tokenize()
        parser = Parser(tokens)
        node = parser.parse_expr()
        if not (parser.check("NEWLINE") or parser.check("EOF")):
            tok = parser.peek()
            raise SyntaxError(f"unexpected trailing content: {tok.value!r}")
        return self.eval_expr(node, scope)

    # ---- statement execution ----

    def exec_block(self, stmts, scope):
        for stmt in stmts:
            result = self.exec_stmt(stmt, scope)
            if result is not NO_RETURN:
                return result
        return NO_RETURN

    def exec_stmt(self, stmt, scope):
        return getattr(self, f"_exec_{type(stmt).__name__}")(stmt, scope)

    def _exec_VarDecl(self, stmt, scope):
        keyword = "const" if stmt.const else "var"

        if stmt.name in scope.consts:
            raise TypeError(f"cannot reassign const '{stmt.name}'")

        cls = TYPES.get(stmt.type_name)
        if cls is None:
            raise SyntaxError(f"unknown type '{stmt.type_name}'")

        try:
            value = self.eval_expr(stmt.value, scope)
        except (SyntaxError, NameError) as exc:
            raise TypeError(f"{keyword} '{stmt.name}' declared as {stmt.type_name} but {exc}")

        if not isinstance(value, cls):
            raise TypeError(
                f"{keyword} '{stmt.name}' declared as {stmt.type_name} but got {type(value).__name__}"
            )

        scope[stmt.name] = value
        scope.types[stmt.name] = cls
        if stmt.const:
            scope.consts.add(stmt.name)

        return NO_RETURN

    def _exec_Assign(self, stmt, scope):
        if stmt.name not in scope:
            raise NameError(f"undefined variable: {stmt.name!r}")
        if stmt.name in scope.consts:
            raise TypeError(f"cannot reassign const '{stmt.name}'")

        expected_cls = scope.types.get(stmt.name, type(scope[stmt.name]))
        value = self.eval_expr(stmt.value, scope)
        if not isinstance(value, expected_cls):
            raise TypeError(
                f"cannot assign {type(value).__name__} to '{stmt.name}' declared as {expected_cls.__name__}"
            )

        scope[stmt.name] = value
        return NO_RETURN

    def _exec_CompoundAssign(self, stmt, scope):
        if stmt.name not in scope:
            raise NameError(f"undefined variable: {stmt.name!r}")
        if stmt.name in scope.consts:
            raise TypeError(f"cannot reassign const '{stmt.name}'")

        current = scope[stmt.name]

        if stmt.op == "!=":
            if not isinstance(current, Int):
                raise TypeError(f"'!=' expects Int, got {type(current).__name__}")
            if current.value < 0:
                raise ValueError("'!=' is undefined for negative numbers")
            scope[stmt.name] = Int.wrap(math.factorial(current.value))
            return NO_RETURN

        value = self.eval_expr(stmt.value, scope)
        op = {"+=": "+", "-=": "-", "*=": "*"}[stmt.op]
        scope[stmt.name] = self._apply_op(current, op, value)
        return NO_RETURN

    def _exec_FuncDef(self, stmt, scope):
        self.funcs[stmt.name] = Func(stmt.name, stmt.params, stmt.body)
        return NO_RETURN

    def _exec_If(self, stmt, scope):
        for cond, body in stmt.branches:
            if self._truthy(self.eval_expr(cond, scope)):
                return self.exec_block(body, scope)
        if stmt.else_body is not None:
            return self.exec_block(stmt.else_body, scope)
        return NO_RETURN

    def _exec_While(self, stmt, scope):
        while self._truthy(self.eval_expr(stmt.cond, scope)):
            result = self.exec_block(stmt.body, scope)
            if result is not NO_RETURN:
                return result
        return NO_RETURN

    def _exec_For(self, stmt, scope):
        iterable = self.eval_expr(stmt.iterable, scope)
        if isinstance(iterable, List):
            items = iterable.value
        elif isinstance(iterable, Dict):
            items = list(iterable.value.keys())
        elif isinstance(iterable, String):
            items = list(iterable.value)
        else:
            raise TypeError(f"cannot iterate over {type(iterable).__name__}")

        for item in items:
            wrapped = self._wrap_value(item)
            scope[stmt.var_name] = wrapped
            scope.types[stmt.var_name] = type(wrapped)
            result = self.exec_block(stmt.body, scope)
            if result is not NO_RETURN:
                return result

        return NO_RETURN

    @staticmethod
    def _wrap_value(value):
        if isinstance(value, bool):
            return Bool.wrap(value)
        if isinstance(value, int):
            return Int.wrap(value)
        if isinstance(value, str):
            return String.wrap(value)
        if isinstance(value, dict):
            return Dict.wrap(value)
        if isinstance(value, list):
            return List.wrap(value)
        raise TypeError(f"cannot wrap value of type {type(value).__name__}")

    def _exec_Return(self, stmt, scope):
        if stmt.value is None:
            return None
        return self.eval_expr(stmt.value, scope)

    def _exec_Pass(self, stmt, scope):
        return NO_RETURN

    def _exec_ExprStmt(self, stmt, scope):
        self.eval_expr(stmt.expr, scope)
        return NO_RETURN

    @staticmethod
    def _truthy(value):
        if isinstance(value, Bool):
            return value.value
        return bool(value.value)

    # ---- expression evaluation ----

    def eval_expr(self, node, scope):
        return getattr(self, f"_eval_{type(node).__name__}")(node, scope)

    def _eval_IntLit(self, node, scope):
        return Int(node.text)

    def _eval_StringLit(self, node, scope):
        return String.wrap(node.text)

    def _eval_VarsStringLit(self, node, scope):
        return VarsString(node.text, scope, self)

    def _eval_BoolLit(self, node, scope):
        return Bool.wrap(node.value)

    def _eval_Name(self, node, scope):
        if node.name not in scope:
            raise NameError(f"undefined variable: {node.name!r}")
        return scope[node.name]

    def _eval_BinOp(self, node, scope):
        left = self.eval_expr(node.left, scope)
        right = self.eval_expr(node.right, scope)
        return self._apply_op(left, node.op, right)

    def _eval_Compare(self, node, scope):
        left = self.eval_expr(node.left, scope)
        right = self.eval_expr(node.right, scope)
        return self._apply_comparison(left, node.op, right)

    def _eval_Neg(self, node, scope):
        operand = self.eval_expr(node.operand, scope)
        if not isinstance(operand, Int):
            raise TypeError(f"unary '-' expects Int, got {type(operand).__name__}")
        return Int.wrap(-operand.value)

    def _eval_Factorial(self, node, scope):
        operand = self.eval_expr(node.operand, scope)
        if not isinstance(operand, Int):
            raise TypeError(f"'!' expects Int, got {type(operand).__name__}")
        if operand.value < 0:
            raise ValueError("'!' is undefined for negative numbers")
        return Int.wrap(math.factorial(operand.value))

    def _eval_Call(self, node, scope):
        args = [self.eval_expr(a, scope) for a in node.args]
        if node.name in BUILTINS:
            return BUILTINS[node.name](self, args)
        if node.name in self.funcs:
            return self._invoke(self.funcs[node.name], args)
        raise NameError(f"undefined function: {node.name!r}")

    def _eval_DictLit(self, node, scope):
        result = {}
        for key, value_node in node.pairs:
            result[key] = self.eval_expr(value_node, scope).value
        return Dict.wrap(result)

    def _eval_ListLit(self, node, scope):
        return List.wrap([self.eval_expr(item, scope).value for item in node.items])

    def _invoke(self, func, args):
        if len(args) != len(func.params):
            raise TypeError(
                f"{func.name}() expects {len(func.params)} argument(s), got {len(args)}"
            )
        local_scope = Scope(zip(func.params, args))
        for pname, arg in zip(func.params, args):
            local_scope.types[pname] = type(arg)
        result = self.exec_block(func.body, local_scope)
        return None if result is NO_RETURN else result

    @staticmethod
    def _apply_op(left, op, right):
        a, b = left.value, right.value
        if op == "+":
            result = a + b
        elif op == "-":
            result = a - b
        elif op == "*":
            result = a * b
        elif op == "/":
            if isinstance(a, int) and isinstance(b, int):
                if b == 0:
                    raise ValueError("division by zero")
                result = a // b
            else:
                result = a / b
        elif op == "%":
            if not (isinstance(a, int) and isinstance(b, int)):
                raise TypeError("'%' expects Int operands")
            if b == 0:
                raise ValueError("modulo by zero")
            result = a % b
        else:
            raise SyntaxError(f"unknown operator: {op!r}")

        result_cls = String if isinstance(result, str) else Int
        return result_cls.wrap(result)

    @staticmethod
    def _apply_comparison(left, op, right):
        a, b = left.value, right.value
        if op == ">":
            result = a > b
        elif op == "<":
            result = a < b
        elif op == ">=":
            result = a >= b
        elif op == "<=":
            result = a <= b
        elif op == "=":
            result = a == b
        elif op == "!=":
            result = a != b
        else:
            raise SyntaxError(f"unknown comparison operator: {op!r}")
        return Bool.wrap(result)


if __name__ == "__main__":
    lng = Lang()
    lng.parse('var:String myname = "Youssef"\n'
              "var:Int SCORE = 10\n"
              "const:Int MAX_SCORE = 100\n"
              "print(\"HEY\")\n"
              "print(myname)\n"
              "print(SCORE)\n"
              "print(MAX_SCORE)\n"
              "print(max(SCORE, 3, 42))\n"
              "print(min(SCORE, 3, 42))\n"
              "func add(a, b):\n"
              "    print(a + b)\n"
              "add(SCORE, 5)\n"
              "print(vars'Your score is: {SCORE}')\n"
              "var:Dict users = {\n"
              "'Yehya': {\n"
              "'name': 'YEHYA Jr.'\n"
              "}\n"
              "}\n"
              "print(vars'Welcome {users.Yehya.name}!')")

