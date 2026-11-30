{
  description = "Papousek Server Manager";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  outputs = { self, nixpkgs }: let
    systems = [ "x86_64-linux" "aarch64-linux" ];
    each = nixpkgs.lib.genAttrs systems;
  in {
    packages = each (system: let pkgs = import nixpkgs { inherit system; }; in {
      default = pkgs.stdenvNoCC.mkDerivation {
        pname = "papousek-server-manager";
        version = "1.0.0";
        src = self;
        nativeBuildInputs = [ pkgs.makeWrapper ];
        installPhase = ''
          mkdir -p $out/bin $out/share/papousek-server-manager $out/share/applications
          cp app.py backend.py $out/share/papousek-server-manager/
          cp papousek-server-manager.desktop $out/share/applications/
          makeWrapper ${pkgs.python3.withPackages (p: [ p.pyside6 ])}/bin/python3 $out/bin/papousek-server-manager \
            --add-flags "$out/share/papousek-server-manager/app.py" \
            --prefix PATH : ${pkgs.lib.makeBinPath [ pkgs.openssh pkgs.kdePackages.konsole ]}
        '';
      };
    });
    apps = each (system: { default = { type = "app"; program = "${self.packages.${system}.default}/bin/papousek-server-manager"; }; });
  };
}
