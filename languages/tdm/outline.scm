; Outlines in Zed's project panel and symbol search.

(class_declaration
  "class" @context
  name: (identifier) @name) @item

(interface_declaration
  "interface" @context
  name: (identifier) @name) @item

(enum_declaration
  "enum" @context
  name: (identifier) @name) @item

(type_alias_declaration
  "type" @context
  name: (identifier) @name) @item

(function_declaration
  "async"? @context
  "fn" @context
  name: (identifier) @name) @item

(extern_declaration
  "extern" @context
  name: (identifier) @name) @item

(method_definition
  name: (_) @name) @item

(field_definition
  name: (_) @name) @item

(interface_member
  name: (_) @name) @item

(enum_member
  name: (identifier) @name) @item
