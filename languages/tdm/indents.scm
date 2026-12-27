; Indentation for Zed. Tandem's layout is bracket-driven: a block, a literal,
; an argument list, a parameter list and a type list all open with a bracket
; and close with one, and the closing bracket lines up with the line that
; opened it.
;
; Each pattern captures the enclosing node as @indent and the closing bracket
; as @end, so the range ends at the closing bracket's start and the bracket
; itself is outdented. A bare @end pattern with no @indent in the same match
; creates no range in Zed.

(_
  "{"
  "}" @end) @indent

(_
  "["
  "]" @end) @indent

(_
  "("
  ")" @end) @indent

(_
  "<"
  ">" @end) @indent

; `case` and `default` labels sit one level in from `switch`, and the statements
; under a label sit one level in from the label. The `:` starts the case body's
; range so the label itself stays at the switch body's level.
(switch_case
  ":" @start) @indent
