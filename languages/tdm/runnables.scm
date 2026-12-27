; Runnable code detection for Zed's inline run button.

; `fn main` — run the file with the task tagged `tandem-run`.
((function_declaration
  name: (identifier) @run
  (#eq? @run "main")) @_
  (#set! tag tandem-run))
