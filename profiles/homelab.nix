{ config, lib, ... }:
{
  home = {
    username = "scrungus";
    homeDirectory = "/home/scrungus";
    sessionPath = lib.mkAfter [
      "${config.home.profileDirectory}/bin"
      "/home/linuxbrew/.linuxbrew/bin"
      "${config.home.homeDirectory}/.bun/bin"
    ];
  };

  home.file.".agents/skills/homelab-desktop" = {
    source = ../agent-config/homelab/skills/homelab-desktop;
    recursive = true;
  };

  programs.zsh = {
    shellAliases = {
      claude = "codex";
      np = "_apply_home_manager";
    };
    envExtra = ''
      [[ ! -r "$HOME/.cargo/env" ]] || source "$HOME/.cargo/env"
    '';
    initContent = ''
      _apply_home_manager() {
        local profile=homelab
        [[ ! -f "$HOME/.local/share/np-codex/enabled" ]] || profile=homelab-sync
        command home-manager --extra-experimental-features 'nix-command flakes' switch \
          --flake "$HOME/np#$profile" "$@"
      }
      export BUN_INSTALL="$HOME/.bun"
      export NVM_DIR="$HOME/.nvm"
      [[ ! -s "$BUN_INSTALL/_bun" ]] || source "$BUN_INSTALL/_bun"
      [[ ! -s "$NVM_DIR/nvm.sh" ]] || source "$NVM_DIR/nvm.sh"
      [[ ! -s "$NVM_DIR/bash_completion" ]] || source "$NVM_DIR/bash_completion"
      if (( $+commands[kubectl] )); then
        source <(kubectl completion zsh)
      fi
      setopt extended_glob
    '';
  };
}
