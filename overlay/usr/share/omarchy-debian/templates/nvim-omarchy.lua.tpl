-- Omarchy Debian Neovim colorscheme - {name}
vim.cmd("hi clear")
if vim.fn.exists("syntax_on") == 1 then
  vim.cmd("syntax reset")
end
vim.g.colors_name = "omarchy"
vim.o.background = "dark"

local c = {{
  bg = "{background}",
  bg_dark = "{dark_background}",
  bg_light = "{lighter_background}",
  sel = "{selection}",
  muted = "{muted}",
  fg = "{foreground}",
  fg_bright = "{bright_foreground}",
  accent = "{accent}",
  red = "{red}",
  yellow = "{yellow}",
  green = "{green}",
  cyan = "{cyan}",
  blue = "{blue}",
  magenta = "{magenta}",
}}

local set = function(group, opts)
  vim.api.nvim_set_hl(0, group, opts)
end

set("Normal", {{ fg = c.fg, bg = c.bg }})
set("NormalFloat", {{ fg = c.fg, bg = c.bg_dark }})
set("CursorLine", {{ bg = c.bg_light }})
set("Visual", {{ bg = c.sel }})
set("LineNr", {{ fg = c.muted }})
set("CursorLineNr", {{ fg = c.accent, bold = true }})
set("StatusLine", {{ fg = c.fg_bright, bg = c.bg_dark }})
set("StatusLineNC", {{ fg = c.muted, bg = c.bg_dark }})
set("VertSplit", {{ fg = c.muted, bg = c.bg }})
set("Search", {{ fg = c.bg_dark, bg = c.accent }})
set("Comment", {{ fg = c.muted, italic = true }})
set("String", {{ fg = c.green }})
set("Number", {{ fg = c.yellow }})
set("Boolean", {{ fg = c.yellow }})
set("Keyword", {{ fg = c.magenta, bold = true }})
set("Function", {{ fg = c.blue }})
set("Type", {{ fg = c.cyan }})
set("Identifier", {{ fg = c.fg_bright }})
set("Constant", {{ fg = c.yellow }})
set("Operator", {{ fg = c.cyan }})
set("Error", {{ fg = c.red, bold = true }})
set("WarningMsg", {{ fg = c.yellow }})
set("DiagnosticError", {{ fg = c.red }})
set("DiagnosticWarn", {{ fg = c.yellow }})
set("DiagnosticInfo", {{ fg = c.cyan }})
set("DiagnosticHint", {{ fg = c.blue }})
