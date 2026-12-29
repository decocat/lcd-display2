{ config, lib, pkgs, ... }:

let
  cfg = config.services.lcd-display;
  toml = pkgs.formats.toml { };
in
{
  options.services.lcd-display = {
    enable = lib.mkEnableOption "the 16x2 LCD daemon as a systemd user service";

    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.callPackage ./package.nix { };
      defaultText = lib.literalMD "this flake's package, built with the system's nixpkgs";
      description = "The lcd-display package to run.";
    };

    settings = lib.mkOption {
      inherit (toml) type;
      default = { };
      example = {
        auto.order = [ "vu" "music" ];
        song.ignore = [ "firefox" ];
        resources.cpu = 95;
      };
      description = ''
        Overrides for the defaults in `lcd_display/config.py`. The user running
        the service needs access to `port`, usually through the `dialout` group.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];

    systemd.user.services.lcd-display = {
      description = "16x2 LCD apps and overlays";
      wantedBy = [ "graphical-session.target" ];
      partOf = [ "graphical-session.target" ];
      after = [ "graphical-session.target" "pipewire.service" "wireplumber.service" ];

      # User units exist for every user; keep login greeters off the port.
      unitConfig.ConditionUser = "!@system";

      serviceConfig = {
        ExecStart = lib.escapeShellArgs [
          (lib.getExe cfg.package)
          "daemon"
          "--config"
          (toml.generate "lcd-display.toml" cfg.settings)
        ];
        Restart = "on-failure";
        RestartSec = 3;
      };
    };
  };
}
