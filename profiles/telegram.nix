{ config, pkgs, lib, ... }:
let
  home = config.home.homeDirectory;
  root = "${home}/.local/share/telegram-codex";
  source = pkgs.runCommand "telegram-codex" {} ''
    mkdir -p "$out"
    cp ${../telegram/receipts.py} "$out/receipts.py"
    cp ${../telegram/night.py} "$out/night.py"
    cp ${../telegram/mobile.py} "$out/mobile.py"
    cp ${../telegram/bridge.py} "$out/bridge.py"
    cp ${../telegram/codex.py} "$out/codex.py"
    cp ${../telegram/uploads.py} "$out/uploads.py"
    cp ${../telegram/state.py} "$out/state.py"
  '';
  python = "${pkgs.python3}/bin/python3";
  cli = pkgs.writeShellScriptBin "assistant" ''
    exec ${python} ${source}/state.py "$@"
  '';
  path = lib.concatStringsSep ":" [
    "${cli}/bin" "${home}/.local/bin" "${home}/.cargo/bin"
    "${config.home.profileDirectory}/bin" "/home/linuxbrew/.linuxbrew/bin"
    "${home}/.bun/bin" "/nix/var/nix/profiles/default/bin"
    "/usr/local/sbin" "/usr/local/bin" "/usr/sbin" "/usr/bin" "/bin" "/snap/bin"
  ];
in {
  # Keep this selection on subsequent interactive np switches.
  programs.zsh.shellAliases.np = lib.mkForce
    ''home-manager --extra-experimental-features "nix-command flakes" switch --flake "$HOME/np#homelab-telegram"'';
  home.file.".local/share/telegram-codex/bin/assistant".source = "${cli}/bin/assistant";
  systemd.user.services.telegram-codex = {
    Unit = {
      Description = "Private Telegram Codex bridge";
      StartLimitIntervalSec = 0;
    };
    Service = {
      ExecStart = "${python} -u ${source}/bridge.py";
      Environment = [ "PATH=${path}" "TZ=Europe/London" "HEARTBEAT_SECONDS=3600" "NIGHT_CONTINUE=1" "GIT_TERMINAL_PROMPT=0" ];
      EnvironmentFile = "-%h/.config/telegram-codex/settings";
      WorkingDirectory = home;
      UMask = "0077";
      Restart = "always";
      RestartSec = 10;
      TimeoutStopSec = 20;
    };
    Install.WantedBy = [ "default.target" ];
  };
}
