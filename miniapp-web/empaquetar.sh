#!/bin/sh
# Empaqueta web/ de un commit o tag y escribe cómo comprobarlo.
#   ./empaquetar.sh v2.0.0
#
# El .tar lo genera `git archive` directamente (sin extraer ni volver a empaquetar), con los
# permisos fijados, así que sale igual en cualquier máquina, sea Linux o macOS, y diga lo que
# diga su umask. La compresión no: gzip de GNU y el de macOS comprimen distinto. Por eso lo que
# hay que comparar es el sha256 del .tar SIN comprimir («contenido») o el árbol de git, no el
# del .tar.gz.
set -eu
ref="${1:-HEAD}"
commit=$(git rev-parse --verify "$ref^{commit}")
nombre="miniapp-web-$(git describe --tags --always "$commit")"

if command -v sha256sum >/dev/null 2>&1; then sha() { sha256sum | cut -d' ' -f1; }
else sha() { shasum -a 256 | cut -d' ' -f1; }; fi

# Desde la raíz de este front o desde su carpeta dentro de otro repositorio (miniapp-web/): el tar
# siempre lleva web/ en la raíz.
pre=$(git rev-parse --show-prefix)
arbol_raiz="$commit${pre:+:${pre%/}}"
git -C "$(git rev-parse --show-toplevel)" -c tar.umask=0022 -c core.autocrlf=false archive --format=tar "$arbol_raiz" web > "$nombre.tar"
contenido=$(sha < "$nombre.tar")
gzip -n -9 -c "$nombre.tar" > "$nombre.tar.gz"
rm "$nombre.tar"

{
  echo "commit     $commit"
  echo "arbol      $(git rev-parse "$commit:${pre}web")   # git rev-parse $ref:${pre}web"
  echo "contenido  $contenido   # gzip -dc $nombre.tar.gz | sha256sum"
  echo "tar.gz     $(sha < "$nombre.tar.gz")   # depende del gzip de cada máquina"
} | tee "$nombre.sha256"
