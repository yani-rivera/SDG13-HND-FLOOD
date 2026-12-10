"""Hydrology on the DEM grid, in pure Python with numba (no OS-specific tools):

  1. priority-flood depression filling (Barnes et al. 2014), seeded from the grid edge
     and from the sea, so every cell can drain out;
  2. D8 flow directions: steepest descent on the filled surface; on flats (filled lakes,
     wide valley floors) each cell drains towards the cell the flood reached it from,
     which always leads to the outlet without adding artificial slopes;
  3. flow accumulation (upstream area) in topological order;
  4. HAND, height above the nearest drainage (Rennó et al. 2008; Nobre et al. 2011):
     for every cell, its height above the stream cell its water first reaches.

References
  Barnes, R., Lehman, C., Mulla, D. (2014). Priority-flood: An optimal depression-filling
    and watershed-labeling algorithm for digital elevation models. Computers & Geosciences
    62, 117-127. doi:10.1016/j.cageo.2013.04.024
  Rennó, C.D. et al. (2008). HAND, a new terrain descriptor using SRTM-DEM. Remote Sensing
    of Environment 112, 3469-3481. doi:10.1016/j.rse.2008.03.018
  Nobre, A.D. et al. (2011). Height Above the Nearest Drainage - a hydrologically relevant
    new terrain model. Journal of Hydrology 404, 13-29. doi:10.1016/j.jhydrol.2011.03.051
"""

import heapq

import numpy as np
from numba import njit

# neighbour offsets (row, col) and distance factor
DR = np.array([-1, -1, 0, 1, 1, 1, 0, -1], dtype=np.int64)
DC = np.array([0, 1, 1, 1, 0, -1, -1, -1], dtype=np.int64)
DIST = np.array([1.0, np.sqrt(2), 1.0, np.sqrt(2), 1.0, np.sqrt(2), 1.0, np.sqrt(2)])


@njit(cache=True)
def _flood(z, nodata):
    """Priority-flood fill. Returns (filled, discoverer index or -1, processing order)."""
    nr, nc = z.shape
    n = nr * nc
    filled = z.copy()
    closed = nodata.copy()
    disc = np.full(n, -1, dtype=np.int64)
    order = np.empty(n, dtype=np.int64)
    k = 0
    heap = [(0.0, np.int64(0), np.int64(0))]
    heap.pop()
    counter = np.int64(0)
    for r in range(nr):                       # seeds: grid edge and land next to the sea
        for c in range(nc):
            if closed[r, c]:
                continue
            seed = r == 0 or c == 0 or r == nr - 1 or c == nc - 1
            if not seed:
                for d in range(8):
                    rr, cc = r + DR[d], c + DC[d]
                    if nodata[rr, cc]:
                        seed = True
                        break
            if seed:
                closed[r, c] = True
                heapq.heappush(heap, (filled[r, c], counter, np.int64(r * nc + c)))
                counter += 1
    while len(heap) > 0:
        v, _, i = heapq.heappop(heap)
        order[k] = i
        k += 1
        r, c = i // nc, i % nc
        for d in range(8):
            rr, cc = r + DR[d], c + DC[d]
            if rr < 0 or cc < 0 or rr >= nr or cc >= nc or closed[rr, cc]:
                continue
            closed[rr, cc] = True
            if filled[rr, cc] < v:
                filled[rr, cc] = v               # fill the depression up to its spill level
            disc[rr * nc + cc] = i
            heapq.heappush(heap, (filled[rr, cc], counter, np.int64(rr * nc + cc)))
            counter += 1
    return filled, disc, order[:k]


@njit(cache=True)
def _flowdir(filled, nodata, disc):
    """Downstream cell index for every cell (-1 = outlet or no data)."""
    nr, nc = filled.shape
    down = np.full(nr * nc, -1, dtype=np.int64)
    for r in range(nr):
        for c in range(nc):
            if nodata[r, c]:
                continue
            best, bd = 0.0, -1
            for d in range(8):
                rr, cc = r + DR[d], c + DC[d]
                if rr < 0 or cc < 0 or rr >= nr or cc >= nc or nodata[rr, cc]:
                    continue
                s = (filled[r, c] - filled[rr, cc]) / DIST[d]
                if s > best:
                    best, bd = s, d
            i = r * nc + c
            if bd >= 0:
                down[i] = (r + DR[bd]) * nc + (c + DC[bd])
            else:
                down[i] = disc[i]                # flat: back along the flood path
    return down


@njit(cache=True)
def _accumulate(down, valid):
    """Upstream cell count (including the cell) and a topological order (upstream first)."""
    n = down.size
    indeg = np.zeros(n, dtype=np.int64)
    for i in range(n):
        if valid[i] and down[i] >= 0:
            indeg[down[i]] += 1
    acc = np.where(valid, 1.0, 0.0)
    order = np.empty(n, dtype=np.int64)
    head, tail = 0, 0
    for i in range(n):
        if valid[i] and indeg[i] == 0:
            order[tail] = i
            tail += 1
    while head < tail:
        i = order[head]
        head += 1
        j = down[i]
        if j >= 0:
            acc[j] += acc[i]
            indeg[j] -= 1
            if indeg[j] == 0:
                order[tail] = j
                tail += 1
    return acc, order[:tail]


@njit(cache=True)
def _hand(z, down, stream, order):
    """Height above the stream cell each cell drains to (downstream processed first)."""
    n = z.size
    ref = np.full(n, np.nan)
    for t in range(order.size - 1, -1, -1):
        i = order[t]
        if stream[i] or down[i] < 0:
            ref[i] = z[i]
        else:
            ref[i] = ref[down[i]]
    return z - ref


@njit(cache=True)
def _off_map(down, stream, coast, order):
    """True where the water leaves the grid at its edge before it reaches a stream, the sea
    or a lake: the river it reaches is off the map, so its height above it is unknown."""
    n = down.size
    out = np.zeros(n, dtype=np.bool_)
    for t in range(order.size - 1, -1, -1):
        i = order[t]
        if stream[i]:
            out[i] = False
        elif down[i] < 0:
            out[i] = not coast[i]
        else:
            out[i] = out[down[i]]
    return out


def route(elev, cell_m, nodata=None):
    """Fill, flow directions and accumulation.
    Returns dict: filled (m), down (flat index, -1 outlet), acc_km2, order."""
    z = np.asarray(elev, dtype="float64")
    nod = np.zeros(z.shape, bool) if nodata is None else np.asarray(nodata, bool)
    z = np.where(nod, 0.0, z)
    filled, disc, _ = _flood(z, nod)
    down = _flowdir(filled, nod, disc)
    acc, order = _accumulate(down, ~nod.ravel())
    acc_km2 = (acc * cell_m * cell_m / 1e6).reshape(z.shape)
    acc_km2[nod] = np.nan
    return {"filled": filled, "down": down, "acc_km2": acc_km2, "order": order}


def hand(elev, routing, streams, nodata=None):
    """HAND in metres (0 on streams, NaN on no data and where the water leaves the map at
    its edge before reaching a stream). Negative values from depressions in the original DEM
    are set to 0. Returns (hand, off_map mask)."""
    from scipy import ndimage
    z = np.asarray(elev, dtype="float64")
    st = np.asarray(streams, bool).ravel()
    h = _hand(z.ravel(), routing["down"], st, routing["order"]).reshape(z.shape)
    h = np.clip(h, 0, None)
    nod = np.zeros(z.shape, bool) if nodata is None else np.asarray(nodata, bool)
    coast = ndimage.binary_dilation(nod, np.ones((3, 3), bool)) & ~nod   # land next to water
    off = _off_map(routing["down"], st, coast.ravel(), routing["order"]).reshape(z.shape) & ~nod
    h[nod | off] = np.nan
    return h, off
