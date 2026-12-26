# Omarchy Debian user shell configuration
case $- in
    *i*) ;;
      *) return ;;
esac

HISTCONTROL=ignoreboth
HISTSIZE=2000
HISTFILESIZE=4000
shopt -s histappend checkwinsize

export EDITOR=nvim
export VISUAL=nvim
export PATH="/usr/local/bin:$HOME/.local/bin:$PATH"
export OMARCHY_PATH=/usr/share/omarchy-debian

PS1='\[\e[1;34m\]omarchy\[\e[0m\] \[\e[1;37m\]\w\[\e[0m\] \[\e[1;34m\]>\[\e[0m\] '

alias ll='ls -alF --color=auto'
alias ls='ls --color=auto'
alias v='nvim'
alias fm='lf'
alias ai='omarchy-agent'
alias theme='omarchy-theme-set'
alias sys='omarchy-sysinfo'
alias mon='btop'

if command -v omarchy-sysinfo >/dev/null 2>&1; then
    omarchy-sysinfo
fi
