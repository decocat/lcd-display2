{
  description = "Apps and overlays for a 16x2 character LCD on a serial port";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      inherit (nixpkgs) lib;
      forAllSystems = f:
        lib.genAttrs [ "x86_64-linux" "aarch64-linux" ]
          (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forAllSystems (pkgs: {
        default = pkgs.callPackage ./nix/package.nix { };
      });

      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell {
          packages = [ pkgs.python3 pkgs.platformio pkgs.pipewire pkgs.playerctl pkgs.wireplumber ];
        };
      });

      nixosModules.default = import ./nix/module.nix;

      # The generated unit and config, without building a whole system.
      checks = forAllSystems (pkgs: {
        package = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
        module =
          let
            nixos = lib.nixosSystem {
              modules = [
                self.nixosModules.default
                {
                  nixpkgs.hostPlatform = pkgs.stdenv.hostPlatform.system;
                  services.lcd-display = {
                    enable = true;
                    settings.song.ignore = [ "firefox" ];
                  };
                  system.stateVersion = lib.trivial.release;
                }
              ];
            };
          in
          nixos.config.systemd.user.units."lcd-display.service".unit;
      });
    };
}
