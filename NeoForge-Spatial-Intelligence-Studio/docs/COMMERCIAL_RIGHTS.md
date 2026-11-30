# Source code, ownership and commercial rights

> **This document states the intended arrangement and the technical facts about the delivery. It is not a contract and not legal advice.** The binding terms are those of the signed agreement between NeoForge Technology and the buyer; have counsel review both.

## Intended transfer (to be confirmed in the contract)
Subject to the agreed contract and to the licences of third-party components, the buyer receives:
* the complete source code of the NeoForge Spatial Intelligence Studio frontend, Python backend, the three processing modules, configuration files, dependency manifests, installation / launch scripts, tests, sample-data generators and documentation;
* the right to use the software commercially, to modify it, to create derivative works and to redistribute it (including to the buyer's own customers), without royalties, subscriptions or per-seat fees;
* ownership (or an exclusive, perpetual, irrevocable licence — whichever the contract specifies) of the NeoForge-authored code. The contract must state this explicitly, including moral/attribution rights where applicable and who owns the trained models/datasets created for the buyer.

## Technical facts supporting those rights
* No obfuscated, minified-only or binary-only application code: `frontend/src` (TypeScript) and `backend/neoforge` (Python) are delivered in full; `frontend/dist` is only a reproducible build (`npm run build`).
* No hidden NeoForge-controlled service, licence server, telemetry, cloud account or remote API is needed. The app binds to `127.0.0.1` and stores data locally.
* All dependencies are permissive (MIT / BSD / Apache-2.0 / ISC); LGPL runtime libraries bundled inside the OpenCV and Shapely wheels are dynamically linked and unmodified. See `THIRD_PARTY_LICENSES.md`.
* AGPL/GPL components (e.g. Ultralytics YOLO) are intentionally excluded to avoid copyleft obligations on the buyer.
* Reproducibility: `scripts/package.sh` rebuilds the release archive; `backend/tests` and the Test Dashboard re-run the automated tests.

## Checklist for the agreement
- [ ] Assignment/licence of copyright in NeoForge-authored code (scope: commercial use, modification, redistribution, sub-licensing).
- [ ] Treatment of third-party licences (list in `THIRD_PARTY_LICENSES.md`) — the buyer is bound by them for those components.
- [ ] Ownership of any labelled datasets, trained models and calibration files created during the project.
- [ ] Orbbec SDK terms (not bundled; `pyorbbecsdk2` is Apache-2.0 but the SDK's extension library has a restrictive Orbbec licence — the buyer installs under Orbbec's terms).
- [ ] Warranty / liability limits; no accuracy guarantee beyond what is demonstrated by physical validation on the buyer's data.
