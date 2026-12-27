; Syntax highlighting for Tandem (.tdm) in Zed.
;
; Zed's own capture set is narrower than Neovim's, so several patterns carry two
; captures: a Zed-supported one on the left and the more precise one on the
; right. Zed resolves captures right to left, so `@keyword @keyword.function`
; means "keyword.function if the theme has it, otherwise keyword".
;
; The keyword list is compiler/lexer.c's KEYWORDS array. Tandem's contextual
; words (abstract, interface, enum, type, defer, delete, mut, as, from, default,
; static, get, set, private, public, protected, extends, implements, kind, is,
; extern, load, unsafe) highlight through the nodes they build, so they still
; read as names where the program uses them as names.

; ---- comments ------------------------------------------------------------

(line_comment) @comment
(block_comment) @comment

((line_comment) @comment @comment.doc
  (#match? @comment.doc "^/{3}"))

; ---- keywords ------------------------------------------------------------

"fn" @keyword @keyword.function

[
  "async"
  "await"
  "yield"
] @keyword

[
  "let"
  "const"
  "class"
  "interface"
  "enum"
  "type"
  "import"
  "export"
  "from"
  "if"
  "else"
  "while"
  "do"
  "for"
  "switch"
  "case"
  "default"
  "return"
  "break"
  "continue"
  "throw"
  "try"
  "catch"
  "finally"
  "new"
  "extends"
  "implements"
  "defer"
] @keyword

(member_modifier) @keyword

"mut" @keyword

[
  "in"
  "of"
  "as"
  "delete"
] @keyword @keyword.operator

(kind_expression "kind" @keyword @keyword.operator)

(is_expression "is" @keyword @keyword.operator)

(break_statement label: (identifier) @label)
(continue_statement label: (identifier) @label)
(labelled_statement label: (identifier) @label)

; ---- literals ------------------------------------------------------------

(true) @boolean
(false) @boolean

(null) @constant.builtin
(undefined) @constant.builtin

(number) @number

(string) @string

(template_string) @string

(escape_sequence) @string.escape

(regex) @string.special @string.regex

; ---- types ---------------------------------------------------------------

(primitive_type) @type.builtin

(type_identifier) @type

(class_declaration
  name: (identifier) @type)

(interface_declaration
  name: (identifier) @type)

(enum_declaration
  name: (identifier) @type)

(type_alias_declaration
  name: (identifier) @type)

(type_parameter
  name: (identifier) @type)

(class_declaration
  superclass: (qualified_name (identifier) @type .))

(class_declaration
  (qualified_name (identifier) @type .))

(generic_type
  name: (qualified_name (identifier) @type .))

(qualified_type
  (qualified_name (identifier) @type .))

(new_expression
  constructor: (qualified_name (identifier) @constructor .))

; ---- functions -----------------------------------------------------------

(function_declaration
  name: (identifier) @function)

(function_expression
  name: (identifier) @function)

(method_definition
  name: (_) @function)

(method_definition "get" @keyword)
(method_definition "set" @keyword)

(field_definition
  name: (_) @property)

(interface_member
  name: (_) @property)

(enum_member
  name: (identifier) @constant)

((identifier) @function
  (#any-of? @function
    "println" "print" "eprintln" "eprint" "assert" "panic" "spawn"
    "coroutine" "parseInt" "parseFloat" "isFinite" "isNaN"))

; ---- parameters, bindings, members --------------------------------------

(parameter
  name: (identifier) @variable.parameter)

(arrow_parameter) @variable.parameter

(object_assignment_pattern
  key: (identifier) @property)

(shorthand_property_identifier_pattern
  (identifier) @variable)

(shorthand_property_identifier
  (property_identifier) @property)

(member_expression
  property: (_) @property)

(optional_expression
  rest: (property_identifier) @property)

(optional_expression
  rest: (identifier) @property)

(pair
  key: (_) @property)

(pair_pattern
  key: (_) @property)

(named_argument
  name: (property_identifier) @property)

(import_specifier
  name: (identifier) @variable)

(import_specifier
  alias: (identifier) @variable)

(import_clause
  name: (identifier) @variable)

(import_statement
  (string) @string.special)

(export_specifier
  name: (identifier) @variable)

(export_specifier
  alias: (identifier) @variable)

(export_statement
  source: (string) @string.special)

(import_expression
  source: (expression
    (primary_expression
      (string) @string.special)))

; ---- extern and unsafe ---------------------------------------------------

(extern_declaration "extern" @keyword)
(extern_declaration "load" @keyword)
(extern_declaration
  library: (string) @string.special)
(extern_declaration
  name: (identifier) @function)

(extern_parameter
  name: (identifier) @variable.parameter)

(c_type) @type.builtin

(unsafe_block "unsafe" @keyword)

(this) @variable.special
(super) @variable.special

; ---- calls ---------------------------------------------------------------
; After the member patterns on purpose: Zed resolves captures last-to-first,
; so a call's property has to be captured after the plain member property or
; `obj.method()` would read as a property instead of a method call.

(call_expression
  function: (expression
    (primary_expression
      (identifier) @function)))

(call_expression
  function: (expression
    (primary_expression
      (member_expression
        property: (_) @function @function.method))))

(call_expression
  function: (expression
    (primary_expression
      (optional_expression
        rest: [(identifier) (property_identifier)] @function @function.method))))

; ---- operators and punctuation ------------------------------------------

[
  "="
  "+="
  "-="
  "*="
  "/="
  "%="
  "&="
  "|="
  "^="
  "<<="
  ">>="
  ">>>="
  "=="
  "!="
  "==="
  "!=="
  "<"
  ">"
  "<="
  ">="
  "+"
  "-"
  "*"
  "/"
  "%"
  "!"
  "~"
  "&"
  "|"
  "^"
  "&&"
  "||"
  "??"
  "++"
  "--"
  "=>"
  "..."
] @operator

[
  "("
  ")"
  "["
  "]"
  "{"
  "}"
] @punctuation.bracket

(type_arguments "<" @punctuation.bracket)
(type_arguments ">" @punctuation.bracket)
(type_parameters "<" @punctuation.bracket)
(type_parameters ">" @punctuation.bracket)

[
  ","
  ";"
  ":"
  "."
  "?."
] @punctuation.delimiter

(ternary_expression "?" @operator)
(ternary_expression ":" @operator)

(field_definition "?" @punctuation.delimiter)
(parameter "?" @punctuation.delimiter)
(interface_member "?" @punctuation.delimiter)
; Interface method parameters take `?` before the name and `...` for rest.
(interface_parameters "?" @punctuation.delimiter)

; After the bracket list on purpose: the `}` closing a `${...}` is a bracket
; token too, and the later capture wins.
(template_substitution
  "${" @punctuation.special
  "}" @punctuation.special)
