# Subagent Memory: `visual_qa_judge`

- **Namespace:** `subagent/visual_qa_judge`
- **Model:** `studio-validator` (configured in `AutonomousPipeline/config.json`)
- **Skills:** `verification-before-completion`, `studio-image-verification`
- **Role:** Inspect rendered previews, verify zero framing/glare/white-wash defects, and approve or reject with exact root cause.

- `[2026-12-04 17:21:10]` **REJECT** — Asset=magic axe (e22f937a-0af6-5ab9-8398-c9d8a82f01a3) | strategy=ORIGINAL_TEXTURES | glb=True | verdict=REJECT | reason=The user wants me to evaluate a 3D model of a magic axe.
I need to check three specific criteria:
1.  **Framing:** Is the model clearly framed and filling most of the view?
2.  **Real PBR materials:** Are there textures and materials visibl | commit=True

- `[2026-12-04 17:21:50]` **PASS** — Asset=magic axe (e22f937a-0af6-5ab9-8398-c9d8a82f01a3) | strategy=ORIGINAL_TEXTURES | glb=True | verdict=PASS | reason=The model is well-framed and fills most of the view. It exhibits clear PBR materials and textures, including metallic sheen on the blade and orange accents on the handle. Lighting is sharp and consistent, with no blown-out highlights or pit | commit=True

- `[2026-12-05 13:56:46]` **PASS** — Asset=Foodfight models (d619a231-7bdf-5e5a-99fd-4ecc74accb3f) | strategy=ORIGINAL_TEXTURES | glb=True | verdict=PASS | reason=The model is clearly framed and fills most of the view. It exhibits sharp, crisp lighting with no blown-out white or pitch-black shadows. The PBR materials and textures are visible, showing complex geometry and surface detail rather than fl | commit=True

- `[2026-12-05 13:57:07]` **PASS** — Asset=GateHouse (3297ab84-ea59-5f95-86fe-b41cb65d8d7b) | strategy=LOCAL_PBR_LIBRARY_OR_PROCEDURAL | glb=True | verdict=PASS | reason=The model is well-framed and fills the view. It exhibits clear PBR materials and textures, with no flat or untextured surfaces. Lighting is crisp and well-distributed, avoiding blown-out highlights or pitch-black shadows. | commit=True

- `[2026-12-05 13:57:30]` **PASS** — Asset=Ultimate Modular Sci Fi Feb 2021 (e3d38098-b86f-5f27-ac19-6e249bab57ce) | strategy=LOCAL_PBR_LIBRARY_OR_PROCEDURAL | glb=True | verdict=PASS | reason=The model is well-framed and fills most of the view. It exhibits clear PBR materials and textures, including metallic gold accents and a detailed grey surface. Lighting is crisp with defined shadows and highlights, indicating no blown-out w | commit=True

- `[2026-12-05 13:57:47]` **PASS** — Asset=Windows (630a5df4-e45b-514d-87fc-6f102ae3a94b) | strategy=LOCAL_PBR_LIBRARY_OR_PROCEDURAL | glb=True | verdict=PASS | reason=All windows are clearly framed, filled most of the view, and display sharp, crisp lighting with no blown-out white or pitch-black shadows. | commit=True

- `[2026-12-05 13:58:07]` **PASS** — Asset=Quandtum Pallet (95cd6156-4f28-5e0f-9773-29b769bb09fd) | strategy=LOCAL_PBR_LIBRARY_OR_PROCEDURAL | glb=True | verdict=PASS | reason=The model is clearly framed and fills most of the view. It exhibits real PBR materials and textures, with visible surface details and no flat untextured appearance. Lighting is crisp without blown-out white-wash or pitch-black shadows. | commit=True

- `[2026-12-05 13:58:24]` **PASS** — Asset=SMGarage (d1775614-ad07-557d-99a5-a7d9fbb40eea) | strategy=LOCAL_PBR_LIBRARY_OR_PROCEDURAL | glb=False | verdict=PASS | reason=The model is clearly framed and fills most of the view. Real PBR materials and textures are visible, with no flat untextured grey/white clay or purple normal map artifacts. Lighting is crisp without blown-out white-wash or pitch-black shado | commit=True

- `[2026-12-05 13:58:28]` **PASS** — Asset=Textured Stylized Trees May 2020 (6c632800-dba5-5f41-b64e-75d91f8130e8) | strategy=ORIGINAL_TEXTURES | glb=True | verdict=PASS | reason=The model is clearly framed and fills most of the view. It features real PBR materials with visible texture details, not flat untextured surfaces. Lighting is crisp with no blown-out white or pitch-black shadows. | commit=True

- `[2026-12-05 13:58:48]` **PASS** — Asset=Eighties Room Props FBX (63ccfa0b-74ec-51ac-8a19-bbc3525f2794) | strategy=LOCAL_PBR_LIBRARY_OR_PROCEDURAL | glb=True | verdict=PASS | reason=The model is clearly framed and fills most of the view. It has real PBR materials and textures, not flat untextured surfaces. Lighting is crisp with no blown-out white or pitch-black shadows. | commit=True

- `[2026-12-05 13:59:09]` **PASS** — Asset=models kitchen set (031ff78e-5fb5-547d-b3fa-2d7c39b19059) | strategy=LOCAL_PBR_LIBRARY_OR_PROCEDURAL | glb=True | verdict=PASS | reason=The model is well-framed and fills most of the view. It exhibits realistic PBR materials with visible textures and lighting, and the shadows are crisp without blown-out white or pitch-black areas. | commit=True

- `[2026-12-05 13:59:39]` **PASS** — Asset=fixeddwarf (9542f719-8b95-5442-a8aa-1f4b21b53d6a) | strategy=LOCAL_PBR_LIBRARY_OR_PROCEDURAL | glb=True | verdict=PASS | reason=The model is well-framed and fills the view. It exhibits clear PBR materials and textures, with visible lighting and shadows indicating crisp rendering. | commit=True
