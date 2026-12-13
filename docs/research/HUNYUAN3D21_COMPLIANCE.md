# Hunyuan3D 2.1 — License Acceptance & Compliance Record

Updated: 2026-12-12  
Scope: local Games-dev ComfyUI/PBR evaluation only.

## Acceptance record

The project owner explicitly accepted the installed **Tencent Hunyuan 3D 2.1 Community License Agreement** in this conversation on 2026-12-12.

The durable receipt is:

- File: AutonomousPipeline/logs/license_acceptance/hunyuan3d21.json
- Accepted: true
- Accepted by: Project owner (explicit approval in this conversation)
- License SHA-256: b79ac5e11ce063b6c6570dbe9686a45a03ba08bd248aa6aa82fb342a23a81c0c
- Notice SHA-256: ffccf6b539a82e6084d14ff064dadd22d33384d6164b07c0c5a3141810df0350

The runtime check re-hashes the installed LICENSE and Notice.txt and requires both hashes, the license name, acceptance date, and accepting party to match the receipt. The legacy --accept-license flag is deprecated and cannot bypass this receipt.

Installed source files:

- G:\Games-dev\Tools\ComfyUI\custom_nodes\ComfyUI-Hunyuan3d-2-1\LICENSE
- G:\Games-dev\Tools\ComfyUI\custom_nodes\ComfyUI-Hunyuan3d-2-1\Notice.txt

Upstream source recorded in the receipt: https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1

## Material conditions recorded from the installed license

1. **Territory:** the Community License excludes the European Union, United Kingdom, and South Korea. Do not use, reproduce, modify, distribute, or display the covered works or outputs in those territories under this agreement.
2. **Commercial scale:** Section 4 requires a separate Tencent license if the covered products/services exceeded one million monthly active users in the preceding calendar month on the model release date.
3. **AI training restriction:** do not use Hunyuan3D 2.1 works, outputs, or results to improve another AI model, except Hunyuan3D 2.1 or its permitted Model Derivatives.
4. **Acceptable Use Policy:** use must comply with applicable law and the incorporated AUP. The AUP includes restrictions on military purposes, harm, exploitation of minors, unlawful or deceptive uses, high-stakes automated decisions, and other prohibited conduct.
5. **Third-party distribution:** provide recipients a copy of the current agreement; mark modified files prominently; include the required Notice.txt for distributions outside a Hosted Service; and preserve applicable third-party notices and license obligations.
6. **Third-party service disclosure:** before deploying a product/service/functionality to third parties, disclose prominently the full legal name and entity of the actual provider and state that Tencent is not affiliated with, associated with, sponsoring, or endorsing the service. The actual provider legal entity must be supplied by the project owner before such deployment.
7. **Outputs and marks:** Tencent claims no rights in generated outputs; the user remains responsible for them. The agreement grants no general Tencent trademark license.

Notice.txt also lists third-party components under separate terms, including Stable Diffusion under MIT and CreativeML Open RAIL++-M terms. Those obligations must be reviewed and preserved wherever the relevant components are used or redistributed.

## Runtime status and operational gate

The latest local comfyui_hunyuan_paint.py --check reports:

- Native Hunyuan3D image-to-mesh: ready.
- Hunyuan3D-2.1 Paint nodes, weights, DINOv2, and required dependencies: ready.
- Installed license and notice hashes: accepted and matching.
- Optional meshlib: unavailable, but not a required Paint dependency.
- First low-VRAM test approval: still required.

**No PBR inference has been run.** License acceptance does not itself authorize the first GPU test. The first test on the RTX 5060 8 GB remains blocked until the separate low-VRAM confirmation is explicitly provided. No external deployment or third-party distribution is authorized by this local acceptance record.
