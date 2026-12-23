; Indentation for Zed. Tandem indents every bracketed body and dedents the
; closing bracket, which is what the `{ ... }` nodes below describe; `case`
; labels line up with their switch body because each case is a statement list.

[
  (block)
  (class_body)
  (interface_body)
  (switch_body)
  (object)
  (array)
  (arguments)
  (parameters)
] @indent

[
  "}"
  "]"
  ")"
] @end

(switch_case ":" @start)
