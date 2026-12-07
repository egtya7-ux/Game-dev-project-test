# Gameplay Engineering Architecture & Roadmap (`UnityAssetLab` / VS 2026)
**Target Genre:** Third-Person Shooter (TPS) / Action Combat / Vehicle Driving / Open-World Missions
**Engine Stack (All Verified Live):** Unity `6000.6.10f1` (URP `17.6.0`), `InputSystem 1.20.1`, `Cinemachine 6.6.0`, `Animation Rigging 6.6.0`, `VFX Graph 17.6.0`, `Behavior 1.0.17`, `Terrain Tools 5.3.4`, `Addressables 2.11.2`, `Timeline 6.6.0`, `Splines 2.9.2`, `ProBuilder 6.1.3`, `AI Navigation 2.0.10`, `glTFast 6.10.1`, `Test Framework 1.8.0`, `Performance Testing 6.6.0`.

## 1. Proposed Modular `.asmdef` Architecture (Create Only When Implementing Each Module)

> Per Phase 3E: Do **not** create empty placeholder assemblies. Introduce each `.asmdef` only as its first real scripts and tests are authored.

```mermaid
flowchart BT
    Core["Studio.Core.asmdef<br/>(Events, Interfaces, DamageData, SaveSchema, ScriptableObject Configs)"]
    Gameplay["Studio.Gameplay.asmdef<br/>(TPS Controller, Camera, Weapons, Health, Abilities)"] --> Core
    AI["Studio.AI.asmdef<br/>(Perception, Cover, Squad, Behavior Graph Nodes)"] --> Core
    AI --> Gameplay
    Vehicles["Studio.Vehicles.asmdef<br/>(WheelCollider Controller, Damage, Enter/Exit, Spline Traffic)"] --> Core
    Vehicles --> Gameplay
    World["Studio.World.asmdef<br/>(Missions, Interactables, Addressables Streaming, Save/Load)"] --> Core
    UI["Studio.UI.asmdef<br/>(HUD, Inventory, Weapon/Health Views, Menus — Subscribes to Core Events)"] --> Core
    Editor["Studio.Editor.asmdef<br/>(StudioAutoPrefabImporter, MixamoHumanoidImporter, Validation Tools)"] --> Core
    Tests["Studio.Tests.EditMode & PlayMode"] --> Gameplay
    Tests --> AI
    Tests --> Vehicles
    Tests --> World
```

**Design Invariants:**
- **Command → Simulation → View Separation:** Keeps core gameplay deterministic, testable in EditMode/PlayMode, and ready for future `Netcode for GameObjects` without rewriting movement/combat/vehicle logic.
- **Data-Driven `ScriptableObject` Definitions:** Weapon stats, vehicle handling curves, damage tables, and mission graphs live in assets (tunable without recompiles).

## 2. Testing Strategy (`Visual Studio 2026` + `Unity Test Framework 1.8.0`)
1. **MSBuild Fast Compile Gate (`Workflow A`):** Run `unity_csharp_compile_diagnose` on every C# change to catch `CS*` errors in seconds before triggering Unity domain reload.
2. **EditMode Unit Tests:** Pure C# logic — damage/armor/resistance math, ammo/reload state machines, cooldown/stamina timers, mission prerequisite graphs, JSON save/load roundtrips.
3. **PlayMode Integration & Soak Tests:** Live physics & prefab tests — TPS ground/jump/crouch/sprint, hitscan/projectile hit detection, `WheelCollider` acceleration/braking/enter-exit, NavMesh enemy patrol-to-combat transitions, and `Performance Testing 6.6.0` frame-time budgets on RTX 5060 `8 GB`.

## 3. Prioritized Implementation Sequence (Next Phases)
1. **Milestone 1 — Core + Player & Camera (`Studio.Core` + `Studio.Gameplay`):** Third-person locomotion (`InputSystem`), shoulder/aim `Cinemachine 6.6.0` rig, `Animation Rigging 6.6.0` upper-body aim IK, EditMode + PlayMode movement tests.
2. **Milestone 2 — Combat, Weapons & Health:** Modular weapon framework (firearms/melee, recoil/spread, reload, hitscan/ballistics), `IDamageable` / hit zones / armor / DoT / medkits, `VFX Graph 17.6.0` muzzle/impact/explosion prefabs.
3. **Milestone 3 — Vehicles & Driving (`Studio.Vehicles`):** `WheelCollider` car controller (suspension, drift, boost, damage, enter/exit transition with player controller), `Splines 2.9.2` traffic/pursuit pathing.
4. **Milestone 4 — Enemy AI (`Studio.AI`):** `Behavior 1.0.17` graphs + `AI Navigation 2.0.10` perception, cover selection, flanking, squad alerts.
5. **Milestone 5 — Missions, World Streaming & HUD (`Studio.World` + `Studio.UI`):** Mission state graph + MIT `Ink` dialogue integration, `Addressables 2.11.2` zone streaming, HUD/inventory/save-load/checkpoints.
