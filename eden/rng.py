"""Générateur pseudo-aléatoire reproductible (splitmix64) à état sérialisable."""
from __future__ import annotations

MASK = (1 << 64) - 1


def _mix(z: int) -> int:
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
    return z ^ (z >> 31)


class Rng:
    def __init__(self, state: int):
        self.state = state & MASK

    def next_u64(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK
        return _mix(self.state)

    def random(self) -> float:
        return self.next_u64() / float(1 << 64)

    def randint(self, a: int, b: int) -> int:
        return a + self.next_u64() % (b - a + 1)

    def uniform(self, a: float, b: float) -> float:
        return a + (b - a) * self.random()

    def choice(self, seq):
        return seq[self.next_u64() % len(seq)]

    def shuffle(self, items: list) -> list:
        for i in range(len(items) - 1, 0, -1):
            j = self.next_u64() % (i + 1)
            items[i], items[j] = items[j], items[i]
        return items


def derived(seed: int, *salt: int) -> Rng:
    """Générateur indépendant dérivé de la graine (n'avance pas l'état principal)."""
    z = seed & MASK
    for s in salt:
        z = _mix((z ^ (s * 0x9E3779B97F4A7C15)) & MASK)
    return Rng(z)
