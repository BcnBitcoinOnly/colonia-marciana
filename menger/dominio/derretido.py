"""Derretido del bien perecedero (D13: 10% cada medianoche).

La tasa es mecánica fija (D12), no configurable por escenario.
Pérdida = 10% redondeado a la centésima, mitades hacia arriba. Se conserva
exactamente: tenencia_despues + perdida = tenencia_antes.
"""

TASA_PCT = 10


def perdida(t: int) -> int:
    """Centésimas que se pierden en una medianoche con tenencia t (centésimas)."""
    if t < 0:
        raise ValueError("tenencia negativa")
    return (t * TASA_PCT + 50) // 100


def derretir(t: int) -> int:
    return t - perdida(t)


def tras_medianoches(t: int, m: int) -> int:
    for _ in range(m):
        t = derretir(t)
    return t


def minimo_para_cubrir(objetivo_c: int, m: int) -> int:
    """Menor tenencia que, tras m derretidos, sigue siendo >= objetivo_c.

    derretir es no decreciente (al sumar 1 centésima la pérdida sube 0 o 1),
    así que basta una búsqueda binaria.
    """
    lo, hi = objetivo_c, max(objetivo_c, 1)
    while tras_medianoches(hi, m) < objetivo_c:
        hi *= 2
    while lo < hi:
        mid = (lo + hi) // 2
        if tras_medianoches(mid, m) >= objetivo_c:
            hi = mid
        else:
            lo = mid + 1
    return lo
