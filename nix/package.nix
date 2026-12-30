{ lib, python3Packages, pipewire, playerctl, wireplumber }:

python3Packages.buildPythonApplication {
  pname = "lcd-display";
  version = "0.2.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ../pyproject.toml
      ../LICENSE
      ../tests
      (lib.fileset.fileFilter (f: f.hasExt "py" || f.hasExt "txt") ../lcd_display)
    ];
  };

  build-system = [ python3Packages.setuptools ];

  makeWrapperArgs = [ "--prefix" "PATH" ":" (lib.makeBinPath [ pipewire playerctl wireplumber ]) ];

  checkPhase = ''
    runHook preCheck
    python -m unittest discover -s tests
    runHook postCheck
  '';

  meta = {
    description = "Apps and overlays for a 16x2 character LCD on a serial port";
    license = lib.licenses.gpl3Only;
    mainProgram = "lcd-display";
    platforms = lib.platforms.linux;
  };
}
