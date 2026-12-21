{ config, lib, pkgs, ... }:
let
  codexSound = pkgs.writeShellApplication {
    name = "codex-sound";
    runtimeInputs = [ pkgs.jq pkgs.zellij ];
    text = builtins.readFile ./config/codex-sound.sh;
  };
  notifyOverride = lib.escapeShellArg (builtins.toJSON [ "${codexSound}/bin/codex-sound" ]);
in
{
  home = {
    stateVersion = "26.05";
    sessionPath = [
      "${config.home.homeDirectory}/.local/bin"
      "${config.home.homeDirectory}/.cargo/bin"
    ];
  };

  programs.home-manager.enable = true;
  programs.zsh = {
    enable = true;
    dotDir = config.home.homeDirectory;
    oh-my-zsh = {
      enable = true;
      theme = "robbyrussell";
      plugins = [ "git" ];
    };
    shellAliases.c = "_codex_with_sound";
    initContent = ''
      _codex_with_sound() {
        if [[ -f "$HOME/.local/share/np-codex/enabled" && -x "$HOME/.local/bin/np-codex" ]]; then
          "$HOME/.local/bin/np-codex" startup >>"$HOME/.local/share/np-codex/startup.log" 2>&1 &!
        fi
        local tui_notifications=true
        local -a notification_args
        notification_args=(-c 'tui.notification_condition="unfocused"' -c 'tui.notification_method="bel"')
    '' + lib.optionalString pkgs.stdenv.hostPlatform.isDarwin ''
        if [[ -n ''${ZELLIJ_PANE_ID-} ]]; then
          tui_notifications='["approval-requested"]'
          notification_args+=(-c notify=${notifyOverride})
        fi
    '' + ''
        command codex "''${notification_args[@]}" -c "tui.notifications=$tui_notifications" "$@"
      }
    '';
  };

  xdg.configFile."git/ignore".text = ''
    **/.claude/settings.local.json
  '';
}
