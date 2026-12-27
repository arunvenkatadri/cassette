# Data sources, licences and attribution

Cassette's code is Apache-2.0 (see [LICENSE](../LICENSE) and [NOTICE](../NOTICE)). This page covers the **data** that the scripts
download, which has its own licences.

**What this repository redistributes: none of it.** Nothing under `data/` is committed (it is git-ignored) and none of it is in the
wheel or sdist. `scripts/fetch_public_screens.py` and `scripts/fetch_knowledge_sources.py` download the files from their original
hosts, with the URL, version and checksum pinned in the script. The files under `results/propose/` are aggregate statistics computed
from the replayed screens (per-seed AUCs, hit fractions, intervals, calibration bins, counts such as "0 of 906,445 annotation rows
cite the Replogle paper"). They contain no per-gene values, annotations, embeddings or expression data from any source below. The
test data in `tests/data/` and `docs/examples/` are synthetic.

If you redistribute any downloaded file or anything derived gene by gene from it (for example a built `kb.npz`), the licence of the
source applies to you, including its attribution requirement.

## Perturbation screens (scPerturb collection)

Downloaded from the scPerturb Zenodo record, which is licensed CC BY 4.0
([doi:10.5281/zenodo.13350497](https://doi.org/10.5281/zenodo.13350497), version 1.4). The record is a redistribution of the screens
as `.h5ad` files; this page does not claim anything about the terms of the original deposits (GEO and the like), so cite scPerturb and
the original study of each screen you use.

| Screen (file in the record) | Used by | Citation |
|---|---|---|
| Replogle 2022, K562 essential (`ReplogleWeissman2022_K562_essential.h5ad`; CRISPRi) | gene benchmarks, harness | Replogle JM, et al. Mapping information-rich genotype-phenotype landscapes with genome-scale Perturb-seq. *Cell* 185:2559-2575 (2022). doi:10.1016/j.cell.2022.05.013, PMID 35688146 |
| Norman 2019, K562 (`NormanWeissman2019_filtered.h5ad`; CRISPRa, pairs) | pair benchmark | Norman TM, et al. Exploring genetic interaction manifolds constructed from rich single-cell phenotypes. *Science* 365:786-793 (2019). doi:10.1126/science.aax4438 |
| Tian 2021, iPSC neurons (`TianKampmann2021_CRISPRi.h5ad`; CRISPRi) | design-conversion checks only | Tian R, et al. Genome-wide CRISPRi/a screens in human neurons link lysosomal failure to ferroptosis. *Nat Neurosci* 24:1020-1034 (2021). doi:10.1038/s41593-021-00862-0 |
| scPerturb | all of the above | Peidli S, et al. scPerturb: harmonized single-cell perturbation data. *Nat Methods* 21:531-540 (2024). doi:10.1038/s41592-023-02144-y |

## Prior-knowledge sources (knowledge benchmark only)

The licence column is what the source states for the files `scripts/fetch_knowledge_sources.py` downloads. All six allow reuse with
attribution (CC BY 4.0) or without conditions (CC0 1.0). How each statement was checked is under "Verification" below.

| Source | Licence | Credit / citation |
|---|---|---|
| Gene Ontology annotations (GOA human, GAF generated 2026-05-21) and ontology (`go-basic.obo`, data-version 2026-07-26), GO release 2026-08-05, archive [doi:10.5281/zenodo.21844811](https://doi.org/10.5281/zenodo.21844811) | CC BY 4.0 | GO asks for these two papers and the release date: Ashburner M, et al. Gene Ontology: tool for the unification of biology. *Nat Genet* 25:25-29 (2000), doi:10.1038/75556; The Gene Ontology Consortium. The Gene Ontology knowledgebase in 2026. *Nucleic Acids Res* 54:D1779-D1792 (2026), doi:10.1093/nar/gkaf1292. https://geneontology.org/docs/go-citation-policy/ |
| STRING v12.0, human (July 2023) | CC BY 4.0 | Szklarczyk D, et al. The STRING database in 2023: protein-protein association networks and functional enrichment analyses for any sequenced genome of interest. *Nucleic Acids Res* 51:D638-D646 (2023), doi:10.1093/nar/gkac1000. (STRING's page lists the 2025 paper, *Nucleic Acids Res* 53:D730-D737, for the current v12.5; v12.0 is the 2023 paper's release.) https://string-db.org |
| DepMap Public 24Q4 (CRISPR Chronos gene effect), via figshare+ | CC BY 4.0 (figshare+ record) | DepMap, Broad (2024). DepMap 24Q4 Public. Figshare+. https://doi.org/10.25452/figshare.plus.27993248.v1. Method: Dempster JM, et al. Chronos: a cell population dynamics model of CRISPR experiments that improves inference of gene fitness effects. *Genome Biol* 22:343 (2021), doi:10.1186/s13059-021-02540-7 |
| GenePT gene embeddings (OpenAI `text-embedding-ada-002` of NCBI gene summaries) | CC BY 4.0 (Zenodo record); see "GenePT" below for the upstream terms | Chen YT, Zou J. Simple and effective embedding model for single-cell biology built from ChatGPT. *Nat Biomed Eng* 9:483-493 (2025; online Dec 2024), doi:10.1038/s41551-024-01284-6 (preprint: doi:10.1101/2023.10.16.562533); data: Zenodo [10833191](https://doi.org/10.5281/zenodo.10833191) |
| Complex Portal, human, release 2026-11-20 (`complextab/9606.tsv`) | CC0 1.0 | Balu S, et al. Complex Portal 2025: predicted human complexes and enhanced visualisation tools for the comparison of orthologous and paralogous complexes. *Nucleic Acids Res* 53:D644-D650 (2025), doi:10.1093/nar/gkae1085 (the paper the portal asks you to cite). https://www.ebi.ac.uk/complexportal |
| Reactome, release 99 (`ReactomePathways.gmt.zip`) | CC0 1.0 (data) | Milacic M, et al. The Reactome Pathway Knowledgebase 2024. *Nucleic Acids Res* 52:D672-D678 (2024), doi:10.1093/nar/gkad1025. https://reactome.org (attribution is encouraged, not required) |

Considered and not used: CORUM (CC BY-NC 4.0, so non-commercial use only), anything needing registration.

### GenePT

The embeddings are numeric vectors computed with OpenAI's `text-embedding-ada-002` from NCBI gene summaries, and Cassette uses only the
`ada_text` embeddings (of NCBI summaries) and, for the circularity audit, the NCBI summary text; not the UniProt-augmented files. The only licence the Zenodo record states is CC BY 4.0; it names no
other terms, and no licence is detected on the GenePT code repository on GitHub (Cassette uses none of its code). Upstream of that: NCBI says it
places no restrictions of its own on its molecular data, though material contributed by others may be protected by its owners' copyright
([NCBI policies](https://www.ncbi.nlm.nih.gov/home/about/policies/)); and OpenAI's current terms assign Output to the customer who
generated it, while forbidding that customer to use Output to build AI models that compete with OpenAI, except for models "primarily
intended to categorize, classify, or organize data (e.g., embeddings or classifiers)" that are not distributed
([OpenAI Services Agreement](https://openai.com/policies/services-agreement/), effective 2026-01-01). Those restrictions bind the account
that generated the embeddings, not a recipient of the CC BY file, and Cassette uses eight principal components of the vectors as features
of a small gene-ranking model, which is not building a competing model. The terms that applied when the embeddings were made (2023-24)
were not read. This is a reading of public terms, not legal advice; check them if you redistribute the embeddings or a model built on them.

## Verification

Every citation above was checked on 2026-12-27 against the Crossref record of its DOI (volume, pages, authors) and, for the 2022
Replogle paper, against PubMed. That check corrected the first author of Replogle 2022 (it is Replogle JM, not RA) and the stale
Complex Portal, GO and GenePT references, and added page numbers and DOIs. Zenodo's record API and the DepMap figshare+ record were read
for the licence, version, DOI and file checksums, and the checksums match the pins in the fetch scripts.

The licence statements were read at these places:

- Gene Ontology: [GO citation policy and license](https://geneontology.org/docs/go-citation-policy/) (CC BY 4.0, release date requested);
  release date, archive DOI and ontology version from `current.geneontology.org`.
- STRING: [string-db.org/cgi/access](https://string-db.org/cgi/access) ("all data and download files in STRING are freely available under
  CC BY 4.0").
- Reactome: [reactome.org/license](https://reactome.org/license) (rendered in a browser): "All data in the Reactome database and files
  derived from that data are licensed under ... (CC0)". Pathway illustrations and art are CC BY 4.0, which Cassette does not use.
- Complex Portal: the portal's [About page](https://www.ebi.ac.uk/complexportal/about) (rendered in a browser): CC0 applies to all data,
  "e.g. PSI-MI XML, MI-JSON and ComplexTab files"; and the NAR 2022 paper ("Our data license is now CC0"). The release 2026-11-20 directory
  exists on the EBI FTP and its `SHA256SUMS` matches the pin for `9606.tsv`.
- scPerturb and GenePT: the Zenodo record metadata (`license: cc-by-4.0`) of each.
- DepMap: the figshare+ record of 24Q4 Public (`CC BY 4.0`, DOI above). **Not verified:** DepMap's own terms page
  (`depmap.org/portal/terms/`) sits behind a bot check that was not bypassed, so Cassette's statement rests on the figshare+ record.
- CORUM: the [CORUM download page](https://mips.helmholtz-muenchen.de/corum/download) ("CC BY-NC 4.0").
- **Not verified:** the licences of the original deposits behind the scPerturb files (GEO and the publishers' supplements), and the
  OpenAI terms in force when GenePT was built.

Terms change; check the current terms before redistributing any of these files.

## Python dependencies

All runtime dependencies (installed set at 0.1.0: anndata, scanpy, pandas, numpy, scipy, scikit-learn, matplotlib, pydantic, pyarrow,
h5py, mcp and their dependencies) are under permissive licences (BSD, MIT, Apache-2.0, PSF, or dual-licensed combinations of these). A few
transitive packages (legacy-api-wrap, session-info2, tqdm) are MPL-2.0, a file-level licence that only applies if you modify those
files; none is vendored here. There is no GPL or AGPL package in the installed set.
