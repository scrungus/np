{ config, lib, pkgs, ... }:
let
  truenasLauncher = pkgs.writeShellScript "codex-truenas-mcp" ''
    exec ${lib.getExe pkgs.nodejs} ${../config/truenas-mcp.mjs}
  '';
  codex = "${config.home.homeDirectory}/.local/bin/codex";
  truenasCommand = "${config.home.homeDirectory}/.local/bin/codex-truenas-mcp";
in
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

  home.file.".local/bin/codex-truenas-mcp".source = truenasLauncher;
  home.activation.registerTrueNasMcp = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
    if [[ -x ${lib.escapeShellArg codex} &&
          -x /usr/local/bin/truenas-mcp &&
          -r "$HOME/.config/truenas-mcp/credentials.env" ]] &&
       ! ${lib.escapeShellArg codex} mcp get truenas >/dev/null 2>&1; then
      run ${lib.escapeShellArg codex} mcp add truenas -- ${lib.escapeShellArg truenasCommand}
    fi
  '';

  programs.zsh = {
    envExtra = ''
      if [[ -r /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh ]]; then
        source /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh
      fi
    '';
    shellAliases.np = "_apply_home_manager";
    initContent = ''
      _apply_home_manager() {
        local config_dir="$HOME/code/np"
        [[ -f "$config_dir/flake.nix" ]] || config_dir="$HOME/code/home-manager"
        local profile=mac
        [[ ! -f "$HOME/.local/share/np-codex/enabled" ]] || profile=mac-sync
        command home-manager --extra-experimental-features 'nix-command flakes' switch \
          --flake "$config_dir#$profile" "$@"
      }
    '';
  };
}
