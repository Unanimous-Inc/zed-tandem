; Text objects for Zed's Vim mode: functions, classes and comments.

; Functions: `fn`, methods, function expressions and arrow functions with a
; block body, arrow functions with an expression body, and `extern`
; declarations with no body.
(function_declaration
  body: (block
    "{"
    (_)* @function.inside
    "}")) @function.around

(method_definition
  body: (block
    "{"
    (_)* @function.inside
    "}")) @function.around

(function_expression
  body: (block
    "{"
    (_)* @function.inside
    "}")) @function.around

(arrow_function
  body: (block
    "{"
    (_)* @function.inside
    "}")) @function.around

((arrow_function
  body: (expression) @function.inside) @function.around)

(extern_declaration) @function.around

; Classes: classes, interfaces and enums.
(class_declaration
  body: (class_body
    "{"
    (_)* @class.inside
    "}")) @class.around

(interface_declaration
  body: (interface_body
    "{"
    (_)* @class.inside
    "}")) @class.around

(enum_declaration
  "{"
  (_)* @class.inside
  "}") @class.around

; Comments: adjacent line comments and block comments.
(line_comment)+ @comment.around
(block_comment) @comment.around
