"""Escenarios en configuración (D12).

Un fichero TOML por escenario con los 6 bienes y los textos de ambientación.
La mecánica (6 bienes, uno perecedero, tasa de derretido) no se configura.
"""

import difflib
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path

NUM_BIENES = 6
TEXTOS_OBLIGATORIOS = (
    "bienvenida", "jugador", "jugadores", "bienes_colectivo", "perecedero_articulo", "deterioro", "lugar",
)


class ErrorEscenario(ValueError):
    pass


def normalizar(s: str) -> str:
    """Minúsculas y sin tildes, para comparar lo que escribe el jugador."""
    d = unicodedata.normalize("NFKD", s.strip().lower())
    return "".join(ch for ch in d if not unicodedata.combining(ch))


def variantes(nombre: str) -> set[str]:
    """D19: el nombre normalizado con una «s» o «es» añadida o quitada al final."""
    n = normalizar(nombre)
    v = {n, n + "s", n + "es"}
    if n.endswith("es"):
        v.add(n[:-2])
    if n.endswith("s"):
        v.add(n[:-1])
    return {x for x in v if x}


@dataclass(frozen=True)
class Bien:
    nombre: str
    inicial: str
    perecedero: bool


@dataclass(frozen=True)
class Escenario:
    id: str
    bienes: tuple[Bien, ...]
    textos: dict
    # D32 y D39: variantes del mensaje narrado de cada mañana; «{lista}» es el encargo del día
    # («4 Tintes, 4 Cuerdas y 4 Semillas»). Sin la sección [encargos], un texto neutro.
    narrado: tuple[str, ...] = ()

    @property
    def perecedero(self) -> int:
        """Índice del bien perecedero."""
        return next(i for i, b in enumerate(self.bienes) if b.perecedero)

    @property
    def no_perecederos(self) -> list[int]:
        return [i for i, b in enumerate(self.bienes) if not b.perecedero]

    def resolver(self, texto: str) -> int | None:
        """Índice del bien por inicial o nombre, sin mayúsculas ni tildes, en singular o plural (D19)."""
        t = normalizar(texto)
        for i, b in enumerate(self.bienes):
            if t == normalizar(b.inicial) or t in variantes(b.nombre):
                return i
        return None

    def sugerir(self, texto: str) -> str | None:
        """Nombre del bien que más se parece a lo escrito, para «¿Querías decir…?»."""
        candidatos = {v: b.nombre for b in self.bienes for v in variantes(b.nombre)}
        m = difflib.get_close_matches(normalizar(texto), list(candidatos), n=1, cutoff=0.6)
        return candidatos[m[0]] if m else None


def desde_dict(d: dict) -> Escenario:
    ident = d.get("id")
    if not ident or not isinstance(ident, str):
        raise ErrorEscenario("falta el id del escenario")
    crudos = d.get("bienes", [])
    if len(crudos) != NUM_BIENES:
        raise ErrorEscenario(f"hacen falta exactamente {NUM_BIENES} bienes; hay {len(crudos)}")
    bienes = []
    for b in crudos:
        nombre, inicial = b.get("nombre", ""), b.get("inicial", "")
        if not nombre or len(inicial) != 1:
            raise ErrorEscenario(f"bien mal definido: {b!r}")
        if normalizar(nombre)[0] != normalizar(inicial):
            raise ErrorEscenario(f"la inicial de {nombre} no es su primera letra")
        bienes.append(Bien(nombre, inicial.upper(), bool(b.get("perecedero", False))))
    nombres = {normalizar(b.nombre) for b in bienes}
    iniciales = {normalizar(b.inicial) for b in bienes}
    if len(nombres) != NUM_BIENES:
        raise ErrorEscenario("hay nombres de bienes repetidos")
    if len(iniciales) != NUM_BIENES:
        raise ErrorEscenario("hay iniciales repetidas")
    if nombres & iniciales:
        raise ErrorEscenario("un nombre coincide con una inicial")
    formas = [variantes(b.nombre) | {normalizar(b.inicial)} for b in bienes]
    for i in range(NUM_BIENES):
        for j in range(i + 1, NUM_BIENES):
            if formas[i] & formas[j]:
                raise ErrorEscenario(f"{bienes[i].nombre} y {bienes[j].nombre} se confunden en singular o plural (D19)")
    if sum(b.perecedero for b in bienes) != 1:
        raise ErrorEscenario("tiene que haber exactamente un bien perecedero")
    textos = d.get("textos", {})
    faltan = [k for k in TEXTOS_OBLIGATORIOS if not textos.get(k)]
    if faltan:
        raise ErrorEscenario(f"faltan textos: {', '.join(faltan)}")
    if textos["perecedero_articulo"] not in ("el", "la"):
        raise ErrorEscenario("perecedero_articulo tiene que ser «el» o «la»")
    narrado = tuple(d.get("encargos", {}).get("narrado", ()))
    if any("{lista}" not in t for t in narrado):
        raise ErrorEscenario("cada variante de [encargos] narrado tiene que llevar «{lista}»")
    return Escenario(ident, tuple(bienes), dict(textos), narrado)


def cargar(ruta: str | Path) -> Escenario:
    with open(ruta, "rb") as f:
        return desde_dict(tomllib.load(f))
