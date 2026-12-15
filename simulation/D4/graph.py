from model import *
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra


def navarea(f):
    # Physical obstacle expands only into the radius-excluded area, so a centre cannot enter a screened cell.
    clear = geom.buffer(-0.201, quad_segs=6)
    x, y = np.nonzero(f.forbidden)
    orig = np.array([f.x0, f.y0])
    a, b = (np.stack([x, y], 1) + orig).T * 0.405
    invalid = sh.union_all(sh.box(a, b, a + 0.405, b + 0.405), grid_size=0.00001)
    fire = sh.box(166.86, 63.99, 168.075, 64.8).buffer(4.202, quad_segs=40)
    return clear.difference(fire).difference(invalid.buffer(0.002))


def make(f, folder):

    nav = navarea(f)
    plan = sim.PilotPlanner(geom, case["goals"], spacing=0.15)
    nd = plan.nodes
    sh.prepare(nav)
    good = sh.contains_xy(nav, *nd.T)
    print("graph", len(nd), np.sum(good), flush=True)
    edges = good[plan.rows] & good[plan.cols]
    ids = np.flatnonzero(edges)
    edges[ids] = sh.covers(
        nav, sh.linestrings(np.stack((nd[plan.rows[ids]], nd[plan.cols[ids]]), axis=1))
    )
    u, v = plan.rows[edges], plan.cols[edges]
    cells = tuple(f.guard.cells_at(nd).T)
    risk = f.risk[cells]
    # Soft preference for clearance along walls. Geometry itself remains unchanged.
    inner = nav.buffer(-0.14, quad_segs=3)
    sh.prepare(inner)
    penalty = 1.0 + risk * 1.35 + 0.10 * (~sh.contains_xy(inner, *nd.T))
    L = plan.lengths[edges]
    cost = L * (penalty[u] + penalty[v]) * 0.5
    graph = csr_matrix((cost, (u, v)), shape=(len(nd), len(nd)))
    dist = []
    pre = []
    metres = []
    for key, g in zip(stairs, goals):
        ds = np.linalg.norm(nd - g, axis=1)
        nodes = np.flatnonzero(good & (ds < 0.33))
        nodes = nodes[
            sh.covers(nav, sh.linestrings(np.stack((nd[nodes], np.tile(g, (len(nodes), 1))), 1)))
        ]
        assert len(nodes)
        du, pr, _ = dijkstra(graph, indices=nodes, min_only=True, return_predecessors=True)
        pr[pr < 0] = np.flatnonzero(pr < 0)
        dist.append(du)
        pre.append(pr)
        m = np.full(len(du), np.inf)
        m[nodes] = ds[nodes]
        for j in np.argsort(du):
            if np.isfinite(du[j]) and j != pr[j]:
                m[j] = m[pr[j]] + math.dist(nd[j], nd[pr[j]])
        metres.append(m)
    dist, pre, metres = map(np.array, (dist, pre, metres))
    valid = np.isfinite(dist).any(0)
    assert (np.isfinite(dist).sum(0)[valid] == 2).all()
    g = nd[valid]
    pr = np.cumsum(valid)[pre[:, valid]] - 1
    for k in range(4):
        missing = ~np.isfinite(dist[k, valid])
        pr[k, missing] = np.flatnonzero(missing)
    np.savez(
        folder / "network.npz",
        nodes=g,
        pre=pr,
        dist=dist[:, valid],
        metres=metres[:, valid],
        area=sh.to_wkb(nav),
    )
