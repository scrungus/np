{
  description = "np: shared Home Manager profiles for home and work";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    home-manager.url = "github:nix-community/home-manager";
    home-manager.inputs.nixpkgs.follows = "nixpkgs";
  };

  outputs = { nixpkgs, home-manager, ... }:
  let
    mkHome = system: profile: home-manager.lib.homeManagerConfiguration {
      pkgs = nixpkgs.legacyPackages.${system};
      modules = [
        ./modules/agent-tools.nix
        ./modules/terminal.nix
        ./modules/editor.nix
        ./home.nix
        profile
      ];
    };
  in {
    homeManagerModules = {
      agent-tools = ./modules/agent-tools.nix;
      terminal = ./modules/terminal.nix;
      editor = ./modules/editor.nix;
    };

    homeConfigurations = let
      withSync = profile: profile.extendModules {
        modules = [ {
          home.file.".codex/AGENTS.md".enable = false;
          home.file.".agents/skills".enable = false;
        } ];
      };
    in rec {
      mac-sync = withSync mac;
      homelab-sync = withSync homelab;
      homelab-telegram = homelab-sync.extendModules { modules = [ ./profiles/telegram.nix ]; };
      mac = mkHome "aarch64-darwin" ./profiles/mac.nix;
      homelab = mkHome "x86_64-linux" ./profiles/homelab.nix;
    };
  };
}
