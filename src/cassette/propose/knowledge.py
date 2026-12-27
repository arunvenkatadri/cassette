"""Public prior knowledge about genes, as features a proposer may use.

Everything here is **gene-level and screen-free**: a :class:`KnowledgeBase` is built from public downloads
(Gene Ontology annotations, Complex Portal, STRING, Reactome, DepMap CRISPR gene effect, GenePT embeddings; see
``scripts/fetch_knowledge_sources.py`` for URL, version, licence and checksum of each) and never sees a perturbation
profile of the screen being replayed. A strategy looks genes up *by name*.

Circularity guards (see ``audit`` in the build script and ``results/propose/README.md``)
* STRING: the ``coexpression`` and ``textmining`` channels are dropped (expression compendia and literature can
  contain this very screen); only neighbourhood, fusion, co-occurrence, experiments and curated-database evidence are kept.
* GO / Complex Portal: annotations that cite the Replogle 2022 paper (PMID:35688146) are dropped (the count found is reported).
* DepMap: every block exists in three variants: all cell lines, K562 removed, all myeloid lines removed (which
  includes K562 and the other CML lines).  The headline model uses the last.
"""

from __future__ import annotations

import gzip
import io
import json
import pickle
import re
import warnings
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SOURCES = ("go", "complex", "string", "reactome", "depmap", "genept")
PMID_REPLOGLE = "35688146"                      # Replogle et al. 2022, Cell (the screen replayed in the benchmark)
KB_CONFIG = {
    "go_terms_size": (15, 300), "go_dims": 8,
    "reactome_terms_size": (10, 400), "reactome_dims": 8,
    "string_min_score": 0.4, "string_dims": 8,
    "string_channels": ["neighborhood", "fusion", "cooccurence", "experimental", "database"],
    "depmap_dims": 6, "depmap_dependent_threshold": -0.5,
    "genept_dims": 8,
}
DEPMAP_VARIANTS = ("nomyeloid", "nok562", "all")   # first = the clean default used by the headline models
CLEAN_DEPMAP = DEPMAP_VARIANTS[0]


# ---------------------------------------------------------------------------------------------------------
@dataclass
class KnowledgeBase:
    """Gene-keyed feature blocks. ``blocks[source]`` is (n_genes, d); rows follow ``genes``."""

    genes: list[str]
    synonyms: dict[str, list[str]]
    blocks: dict[str, np.ndarray]
    block_cols: dict[str, list[str]]
    scalars: dict[str, np.ndarray]                  # per-gene scores for model-free heuristics; NaN = unknown
    meta: dict = field(default_factory=dict)
    _index: dict[str, int] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self._index = {g: i for i, g in enumerate(self.genes)}

    # -- lookup ----------------------------------------------------------------------------------------
    def canon(self, name: str) -> str:
        if name in self._index:
            return name
        c = [s for s in self.synonyms.get(name, ()) if s in self._index]
        return c[0] if len(c) == 1 else name

    def rows(self, names) -> np.ndarray:
        """Row of each gene name in the blocks, -1 when the gene is unknown to every source."""
        return np.array([self._index.get(self.canon(n), -1) for n in names], dtype=int)

    def source_blocks(self, sources) -> list[str]:
        """Names of the feature blocks for a list of source names (``depmap`` = clean default)."""
        out = []
        for s in sources:
            if s not in self.blocks:
                raise KeyError(f"unknown knowledge source {s!r}; have {sorted(self.blocks)}")
            out.append(s)
        return out

    def features(self, names, sources) -> np.ndarray:
        """(len(names), d) matrix. Unknown genes get zeros in every block (blocks carry their own missing flags)."""
        r = self.rows(names)
        ok = r >= 0
        parts = []
        for s in self.source_blocks(sources):
            B = self.blocks[s]
            M = np.zeros((len(r), B.shape[1]))
            M[ok] = B[r[ok]]
            parts.append(M)
        return np.column_stack(parts) if parts else np.zeros((len(r), 0))

    def feature_names(self, sources) -> list[str]:
        return [f"{s}:{c}" for s in self.source_blocks(sources) for c in self.block_cols[s]]

    def scalar(self, key: str, names) -> np.ndarray:
        r = self.rows(names)
        v = np.full(len(r), np.nan)
        ok = r >= 0
        v[ok] = self.scalars[key][r[ok]]
        return v

    def coverage(self, names) -> dict[str, float]:
        """Share of ``names`` for which each source has an entry (not imputed)."""
        r = self.rows(names)
        out = {}
        for s, col in self.meta.get("has", {}).items():
            has = np.asarray(self.scalars[col]) > 0
            out[s] = float(np.mean([(ri >= 0 and has[ri]) for ri in r]))
        return out

    # -- persistence -----------------------------------------------------------------------------------
    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        arrays = {f"block__{k}": v.astype(np.float32) for k, v in self.blocks.items()}
        arrays.update({f"scalar__{k}": v.astype(np.float32) for k, v in self.scalars.items()})
        np.savez_compressed(path, genes=np.array(self.genes), synonyms=json.dumps(self.synonyms),
                            block_cols=json.dumps(self.block_cols), meta=json.dumps(self.meta), **arrays)

    @classmethod
    def load(cls, path: str | Path) -> "KnowledgeBase":
        z = np.load(path, allow_pickle=False)
        blocks = {k[7:]: z[k].astype(np.float64) for k in z.files if k.startswith("block__")}
        scalars = {k[8:]: z[k].astype(np.float64) for k in z.files if k.startswith("scalar__")}
        return cls([str(g) for g in z["genes"]], json.loads(str(z["synonyms"])), blocks, json.loads(str(z["block_cols"])),
                   scalars, json.loads(str(z["meta"])))


# ---- building -------------------------------------------------------------------------------------------
def _read_gaf(path: Path):
    import pandas as pd

    gaf = pd.read_csv(path, sep="\t", comment="!", header=None, dtype=str, usecols=[1, 2, 3, 4, 5, 6, 10], compression="gzip")
    gaf.columns = ["uniprot", "sym", "qual", "go", "ref", "ev", "syn"]
    return gaf


def _parse_obo(path: Path) -> dict[str, set[str]]:
    parents: dict[str, set[str]] = {}
    cur, obsolete = None, False
    for line in path.read_text().splitlines():
        if line.startswith("[Term]"):
            cur, obsolete = None, False
        elif line.startswith("[Typedef]"):
            cur = None
        elif line.startswith("id: GO:"):
            cur = line[4:].strip()
            parents.setdefault(cur, set())
        elif cur and line.startswith("is_obsolete: true"):
            obsolete = True
            parents.pop(cur, None)
        elif cur and not obsolete:
            m = re.match(r"is_a: (GO:\d+)", line) or re.match(r"relationship: part_of (GO:\d+)", line)
            if m:
                parents[cur].add(m.group(1))
    return parents


def _ancestors(parents: dict[str, set[str]]) -> dict[str, set[str]]:
    memo: dict[str, set[str]] = {}

    def anc(t: str) -> set[str]:
        if t in memo:
            return memo[t]
        memo[t] = set()           # guards against cycles
        s = {t}
        for p in parents.get(t, ()):
            s |= anc(p)
        memo[t] = s
        return s

    for t in list(parents):
        anc(t)
    return memo


def _binary_svd(rows: list[int], cols: list[int], shape: tuple[int, int], dims: int, seed: int = 0) -> np.ndarray:
    """idf-weighted binary membership matrix -> truncated SVD scores (genes x dims)."""
    import scipy.sparse as sp
    from sklearn.decomposition import TruncatedSVD

    M = sp.csr_matrix((np.ones(len(rows)), (rows, cols)), shape=shape)
    M.data[:] = 1.0
    df = np.asarray(M.sum(0)).ravel()
    idf = np.log((shape[0] + 1) / (df + 1)) + 1.0
    M = M @ sp.diags(idf)
    k = min(dims, min(shape) - 1)
    Z = TruncatedSVD(k, random_state=seed).fit_transform(M)
    if Z.shape[1] < dims:
        Z = np.pad(Z, ((0, 0), (0, dims - Z.shape[1])))
    return Z


class _Builder:
    def __init__(self, root: Path, cfg: dict):
        self.root, self.cfg = Path(root), cfg
        self.audit: dict = {}
        self.syn: dict[str, set[str]] = {}
        self.canon_syms: set[str] = set()
        self.uni2sym: dict[str, str] = {}
        self.tables: dict[str, tuple[dict[str, np.ndarray], list[str]]] = {}   # source -> ({symbol: row}, columns)
        self.scalar_tables: dict[str, dict[str, float]] = {}

    def canon(self, s: str) -> str:
        if s in self.canon_syms:
            return s
        c = self.syn.get(s)
        return next(iter(c)) if c and len(c) == 1 else s

    # ---- GO -----------------------------------------------------------------------------------------
    def go(self) -> None:
        gaf = _read_gaf(self.root / "go/goa_human.gaf.gz")
        n0 = len(gaf)
        self.audit["go_rows_total"] = int(n0)
        self.audit["go_rows_citing_replogle2022"] = int(gaf.ref.str.contains(PMID_REPLOGLE, na=False).sum())
        self.audit["go_rows_dropped_ND_or_NOT"] = int(((gaf.ev == "ND") | gaf.qual.str.contains("NOT", na=False)).sum())
        evidence_counts = gaf.ev.value_counts().to_dict()
        self.audit["go_evidence_codes"] = {k: int(v) for k, v in evidence_counts.items()}
        gaf = gaf[~gaf.ref.str.contains(PMID_REPLOGLE, na=False) & (gaf.ev != "ND") & ~gaf.qual.str.contains("NOT", na=False)]
        self.canon_syms = set(gaf.sym)
        syn: dict[str, set[str]] = {}
        for sy, ss in gaf[["sym", "syn"]].drop_duplicates().itertuples(index=False):
            if isinstance(ss, str):
                for x in ss.split("|"):
                    if x and x not in self.canon_syms:
                        syn.setdefault(x, set()).add(sy)
        self.syn = syn
        self.uni2sym = dict(gaf[["uniprot", "sym"]].drop_duplicates().itertuples(index=False))
        anc = _ancestors(_parse_obo(self.root / "go/go-basic.obo"))
        genes = sorted(self.canon_syms)
        gi = {g: i for i, g in enumerate(genes)}
        pairs = set()
        direct = {}
        for g, t in zip(gaf.sym, gaf.go):
            direct.setdefault(g, set()).add(t)
            for a in anc.get(t, {t}):
                pairs.add((gi[g], a))
        terms_count: dict[str, int] = {}
        for _, a in pairs:
            terms_count[a] = terms_count.get(a, 0) + 1
        lo, hi = self.cfg["go_terms_size"]
        keep = {t: j for j, t in enumerate(sorted(t for t, c in terms_count.items() if lo <= c <= hi))}
        rows = [g for g, a in pairs if a in keep]
        cols = [keep[a] for g, a in pairs if a in keep]
        Z = _binary_svd(rows, cols, (len(genes), len(keep)), self.cfg["go_dims"])
        n_direct = np.array([len(direct.get(g, ())) for g in genes], dtype=float)
        cols_names = ["log_n_terms"] + [f"svd{i}" for i in range(Z.shape[1])]
        F = np.column_stack([np.log1p(n_direct), Z])
        self.tables["go"] = ({g: F[i] for i, g in enumerate(genes)}, cols_names)
        self.audit["go_terms_used"] = len(keep)
        self.audit["go_genes"] = len(genes)

    # ---- Complex Portal -----------------------------------------------------------------------------
    def complexes(self) -> None:
        import pandas as pd

        cp = pd.read_csv(self.root / "complexportal/9606.tsv", sep="\t", dtype=str)
        xref = cp["Cross references"].fillna("")
        cites = xref.str.contains(PMID_REPLOGLE)
        self.audit["complex_n_complexes"] = int(len(cp))
        self.audit["complex_citing_replogle2022"] = int(cites.sum())
        cp = cp[~cites]
        members: list[set[str]] = []
        for cell in cp["Expanded participant list"].fillna(cp["Identifiers (and stoichiometry) of molecules in complex"]):
            syms = set()
            for tok in str(cell).split("|"):
                acc = re.sub(r"\(.*\)$", "", tok).split("-")[0].split("_")[0]
                sym = self.uni2sym.get(acc)
                if sym:
                    syms.add(self.canon(sym))
            members.append(syms)
        per_gene: dict[str, list[int]] = {}
        for m in members:
            for g in m:
                per_gene.setdefault(g, []).append(len(m))
        cols = ["in_complex", "log_n_complexes", "log_max_size", "log_mean_size"]
        table = {}
        for g, sizes in per_gene.items():
            table[g] = np.array([1.0, np.log1p(len(sizes)), np.log(max(sizes)), np.log(np.mean(sizes))])
        self.tables["complex"] = (table, cols)
        self.scalar_tables["complex_max_size"] = {g: float(max(s)) for g, s in per_gene.items()}
        self.audit["complex_genes"] = len(per_gene)

    # ---- STRING -------------------------------------------------------------------------------------
    def string(self) -> None:
        import pandas as pd
        import scipy.sparse as sp
        from sklearn.decomposition import TruncatedSVD

        info = pd.read_csv(self.root / "string/9606.protein.info.v12.0.txt.gz", sep="\t")
        name = dict(zip(info["#string_protein_id"], info["preferred_name"]))
        chan = self.cfg["string_channels"]
        df = pd.read_csv(self.root / "string/9606.protein.links.detailed.v12.0.txt.gz", sep=" ",
                         usecols=["protein1", "protein2"] + chan + ["coexpression", "textmining", "combined_score"],
                         dtype={c: np.int32 for c in chan + ["coexpression", "textmining", "combined_score"]})
        self.audit["string_edges_directed_total"] = int(len(df))
        s = np.ones(len(df))
        for c in chan:
            s *= 1.0 - df[c].to_numpy() / 1000.0
        w = 1.0 - s
        keep = w >= self.cfg["string_min_score"]
        self.audit["string_edges_kept_directed"] = int(keep.sum())
        self.audit["string_edges_only_supported_by_coexpression_or_textmining"] = int(((df.combined_score.to_numpy() / 1000.0 >= self.cfg["string_min_score"]) & ~keep).sum())
        p1 = df.protein1.to_numpy()[keep].astype(object)
        p2 = df.protein2.to_numpy()[keep].astype(object)
        w = w[keep]
        g1 = np.array([self.canon(name.get(p, p)) for p in p1])
        g2 = np.array([self.canon(name.get(p, p)) for p in p2])
        genes = sorted(set(g1) | set(g2))
        gi = {g: i for i, g in enumerate(genes)}
        r = np.array([gi[g] for g in g1]); c = np.array([gi[g] for g in g2])
        A = sp.coo_matrix((w, (r, c)), shape=(len(genes), len(genes))).tocsr()
        A = A.maximum(A.T)
        A.setdiag(0); A.eliminate_zeros()
        deg = np.asarray((A > 0).sum(1)).ravel().astype(float)
        wdeg = np.asarray(A.sum(1)).ravel()
        d = np.maximum(wdeg, 1e-9) ** -0.5
        N = sp.diags(d) @ A @ sp.diags(d)
        Z = TruncatedSVD(self.cfg["string_dims"], random_state=0).fit_transform(N)
        F = np.column_stack([np.log1p(deg), np.log1p(wdeg), Z])
        cols = ["log_degree", "log_wdegree"] + [f"svd{i}" for i in range(Z.shape[1])]
        self.tables["string"] = ({g: F[i] for i, g in enumerate(genes)}, cols)
        self.scalar_tables["string_degree"] = {g: float(deg[i]) for i, g in enumerate(genes)}
        self.audit["string_genes"] = len(genes)

    # ---- Reactome -----------------------------------------------------------------------------------
    def reactome(self) -> None:
        z = zipfile.ZipFile(self.root / "reactome/ReactomePathways.gmt.zip")
        pw = []
        for line in z.read("ReactomePathways.gmt").decode().splitlines():
            p = line.split("\t")
            if len(p) > 3 and p[1].startswith("R-HSA"):
                pw.append({self.canon(g) for g in p[2:] if g})
        genes = sorted(set().union(*pw))
        gi = {g: i for i, g in enumerate(genes)}
        lo, hi = self.cfg["reactome_terms_size"]
        rows, cols = [], []
        j = 0
        for s in pw:
            if lo <= len(s) <= hi:
                for g in s:
                    rows.append(gi[g]); cols.append(j)
                j += 1
        Z = _binary_svd(rows, cols, (len(genes), j), self.cfg["reactome_dims"])
        n_pw = np.zeros(len(genes))
        for s in pw:
            for g in s:
                n_pw[gi[g]] += 1
        F = np.column_stack([np.log1p(n_pw), Z])
        self.tables["reactome"] = ({g: F[i] for i, g in enumerate(genes)}, ["log_n_pathways"] + [f"svd{i}" for i in range(Z.shape[1])])
        self.audit["reactome_pathways_used"] = j
        self.audit["reactome_genes"] = len(genes)

    # ---- DepMap -------------------------------------------------------------------------------------
    def depmap(self) -> None:
        import pandas as pd

        model = pd.read_csv(self.root / "depmap/Model.csv", dtype=str)
        eff = pd.read_csv(self.root / "depmap/CRISPRGeneEffect.csv", index_col=0)
        eff = eff.astype(np.float32)
        model = model.set_index("ModelID")
        lines = eff.index.intersection(model.index)
        eff, model = eff.loc[lines], model.loc[lines]
        k562 = model.index[model.StrippedCellLineName.str.upper() == "K562"].tolist()
        myeloid = model.index[model.OncotreeLineage == "Myeloid"].tolist()
        self.audit["depmap_n_lines"] = int(len(lines))
        self.audit["depmap_k562_ids"] = k562
        self.audit["depmap_n_myeloid_lines_removed_in_clean_variant"] = int(len(set(myeloid) | set(k562)))
        self.audit["depmap_removed_lines_clean"] = sorted(model.loc[sorted(set(myeloid) | set(k562)), "CellLineName"].tolist())
        syms = [self.canon(re.sub(r" \(\d+\)$", "", c)) for c in eff.columns]
        variants = {"all": list(lines), "nok562": [l for l in lines if l not in k562],
                    "nomyeloid": [l for l in lines if l not in set(myeloid) | set(k562)]}
        thr = self.cfg["depmap_dependent_threshold"]
        cols = ["mean", "min", "sd", "frac_dependent"] + [f"pc{i}" for i in range(self.cfg["depmap_dims"])]
        for v, ids in variants.items():
            X = eff.loc[ids].to_numpy(dtype=np.float64).T                 # genes x lines
            miss = np.isnan(X).mean(1) > 0.5
            with np.errstate(all="ignore"), warnings.catch_warnings():
                warnings.simplefilter("ignore")
                mean = np.nanmean(X, axis=1)
                lo = np.nanmin(X, axis=1)
                sd = np.nanstd(X, axis=1)
                frac = np.nanmean(np.where(np.isnan(X), np.nan, X < thr), axis=1)
            Xf = np.where(np.isnan(X), np.nan_to_num(mean)[:, None], X)
            Xf = Xf - Xf.mean(0, keepdims=True)
            U, S, _ = np.linalg.svd(Xf[~miss], full_matrices=False)
            k = self.cfg["depmap_dims"]
            P = np.zeros((len(X), k))
            P[~miss] = U[:, :k] * S[:k]
            F = np.column_stack([mean, lo, sd, frac, P])
            med = np.nanmedian(F[~miss, :4], axis=0)
            F[miss, :4] = med
            tab = {}
            for i, s in enumerate(syms):
                if not miss[i] and s not in tab:
                    tab[s] = F[i]
            self.tables["depmap" if v == CLEAN_DEPMAP else f"depmap_{v}"] = (tab, cols)
            self.scalar_tables[f"depmap_{v}_mean"] = {s: float(F[i, 0]) for i, s in enumerate(syms) if not miss[i]}
        K = eff.loc[k562[0]].to_numpy(dtype=np.float64) if k562 else None
        if K is not None:
            self.scalar_tables["depmap_k562_only"] = {s: float(K[i]) for i, s in enumerate(syms) if not np.isnan(K[i])}

    # ---- GenePT -------------------------------------------------------------------------------------
    def genept(self) -> None:
        zpath = self.root / "genept/GenePT_emebdding_v2.zip"
        name = "GenePT_emebdding_v2/GenePT_gene_embedding_ada_text.pickle"
        with zipfile.ZipFile(zpath) as z:
            emb = _safe_unpickle(z.read(name))
            summaries = json.loads(z.read("GenePT_emebdding_v2/NCBI_summary_of_genes.json"))
        keys = sorted(emb)
        M = np.array([np.asarray(emb[k], dtype=np.float64) for k in keys])
        mean = M.mean(0)
        U, S, Vt = np.linalg.svd(M - mean, full_matrices=False)
        k = self.cfg["genept_dims"]
        Z = (M - mean) @ Vt[:k].T
        Z = Z / Z.std(0)
        tab = {self.canon(g): Z[i] for i, g in enumerate(keys)}
        self.tables["genept"] = (tab, [f"pc{i}" for i in range(k)])
        txt = [str(v) for v in (summaries.values() if isinstance(summaries, dict) else summaries)]
        self.audit["genept_n_genes"] = len(keys)
        self.audit["genept_summaries_mentioning_K562"] = int(sum("K562" in t or "K-562" in t for t in txt))
        self.audit["genept_summaries_mentioning_perturb_seq"] = int(sum(bool(re.search(r"perturb-?seq", t, re.I)) for t in txt))
        self.audit["genept_summaries_total"] = len(txt)


class _Restricted(pickle.Unpickler):
    """The GenePT pickle holds plain numpy arrays and containers. Anything else is refused (downloaded files are untrusted)."""

    ALLOWED = {("numpy", "ndarray"), ("numpy", "dtype"), ("numpy.core.multiarray", "_reconstruct"), ("numpy._core.multiarray", "_reconstruct"),
               ("numpy.core.multiarray", "scalar"), ("numpy._core.multiarray", "scalar"), ("builtins", "dict"), ("builtins", "list"),
               ("collections", "OrderedDict"), ("builtins", "set"), ("builtins", "tuple"), ("builtins", "float")}

    def find_class(self, module, name):
        if (module, name) in self.ALLOWED:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"refusing to load {module}.{name} from a downloaded pickle")


def _safe_unpickle(raw: bytes):
    return _Restricted(io.BytesIO(raw)).load()


def build_knowledge_base(root: str | Path, cfg: dict | None = None, sources=SOURCES) -> KnowledgeBase:
    """Build from the files fetched by ``scripts/fetch_knowledge_sources.py`` (under ``root``)."""
    b = _Builder(Path(root), cfg or KB_CONFIG)
    b.go()                                  # first: provides the symbol canonicalisation used by the others
    for s in sources:
        if s != "go":
            getattr(b, "complexes" if s == "complex" else s)()
    universe = set()
    for tab, _ in b.tables.values():
        universe |= set(tab)
    genes = sorted(universe)
    gi = {g: i for i, g in enumerate(genes)}
    blocks, block_cols, scalars, has = {}, {}, {}, {}
    for name, (tab, cols) in b.tables.items():
        B = np.zeros((len(genes), len(cols)))
        present = np.zeros(len(genes))
        for g, v in tab.items():
            B[gi[g]] = v
            present[gi[g]] = 1.0
        base = name.split("_")[0]
        if base in ("depmap", "genept"):          # imputed sources: fill absent genes with the block mean and flag them
            mu = B[present > 0].mean(0)
            B[present == 0] = mu
            B = np.column_stack([B, 1.0 - present])
            cols = cols + ["absent"]
        blocks[name], block_cols[name] = B, list(cols)
        scalars[f"has_{name}"] = present
        has[name] = f"has_{name}"
    for key, tab in b.scalar_tables.items():
        v = np.full(len(genes), np.nan)
        for g, x in tab.items():
            v[gi[g]] = x
        scalars[key] = v
    syn = {k: sorted(v) for k, v in b.syn.items() if len(v) == 1}
    meta = {"config": cfg or KB_CONFIG, "audit": b.audit, "has": has, "n_genes": len(genes), "depmap_variants": list(DEPMAP_VARIANTS),
            "clean_depmap": CLEAN_DEPMAP}
    return KnowledgeBase(genes, syn, blocks, block_cols, scalars, meta)


def shuffled_copy(kb: KnowledgeBase, seed: int = 0) -> KnowledgeBase:
    """Negative control: identical tables assigned to the wrong genes (one fixed permutation of rows shared by every block).

    Keeps every marginal distribution and the relations between sources, removes the link between a gene and what is known about it.
    A strategy that gains from knowledge should lose the gain here."""
    perm = np.random.default_rng(seed).permutation(len(kb.genes))
    return KnowledgeBase(list(kb.genes), kb.synonyms, {k: v[perm] for k, v in kb.blocks.items()}, kb.block_cols,
                         {k: v[perm] for k, v in kb.scalars.items()}, {**kb.meta, "shuffled": True, "shuffle_seed": seed})


def make_synthetic_knowledge(genes: list[str], seed: int = 0) -> KnowledgeBase:
    """Small random knowledge base over ``genes`` for tests (no relation to any screen)."""
    rng = np.random.default_rng(seed)
    n = len(genes)
    blocks = {s: rng.normal(size=(n, 4)) for s in SOURCES}
    blocks["depmap_all"] = rng.normal(size=(n, 4))
    blocks["depmap_nok562"] = rng.normal(size=(n, 4))
    cols = {k: [f"c{i}" for i in range(4)] for k in blocks}
    scalars = {"depmap_nomyeloid_mean": rng.normal(size=n), "depmap_all_mean": rng.normal(size=n), "depmap_nok562_mean": rng.normal(size=n),
               "depmap_k562_only": rng.normal(size=n), "complex_max_size": rng.integers(0, 30, n).astype(float),
               "string_degree": rng.integers(0, 80, n).astype(float)}
    return KnowledgeBase(list(genes), {}, blocks, cols, scalars, {"synthetic": True, "has": {}})
