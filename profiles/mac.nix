{ lib, pkgs, ... }:
{
  home = {
    username = "tyler";
    homeDirectory = "/Users/tyler";
    packages = [ (pkgs.callPackage ../packages/try-omarchy.nix { }) ];
    sessionPath = lib.mkAfter [
      "/opt/homebrew/bin"
      "/opt/homebrew/sbin"
    ];
  };

  programs.zsh = {
    shellAliases.np = "_apply_home_manager";
    initContent = ''
      _apply_home_manager() {
        local config_dir="$HOME/Documents/code/np"
        [[ -d "$config_dir" ]] || config_dir="$HOME/Documents/code/home-manager"
        command home-manager --extra-experimental-features 'nix-command flakes' switch \
          --flake "$config_dir#mac" "$@" || return

        local log_dir="''${XDG_STATE_HOME:-$HOME/.local/state}/home-manager"
        mkdir -p -- "$log_dir" || return

        # The restart must survive the shell if np was run inside Zellij.
        command nohup /bin/sh -c '
          zellij kill-all-sessions --yes
          unset ZELLIJ ZELLIJ_PANE_ID ZELLIJ_SESSION_NAME
          exec zellij-new-window
        ' </dev/null >"$log_dir/zellij-restart.log" 2>&1 &!
      }
    '';
  };
}
