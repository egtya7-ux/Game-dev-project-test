/*
verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

BEFORE claiming any status or expressing satisfaction:
1. IDENTIFY: What command proves this claim?
2. RUN: Execute the FULL command (fresh, complete)
3. READ: Full output, check exit code, count failures
4. VERIFY: Does output confirm the claim?
   - If NO: State actual status with evidence
   - If YES: State claim WITH evidence
5. ONLY THEN: Make the claim
Skip any step = lying, not verifying
*/
using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using GamesDevStudio.Editor;

public static class LODFixtureVerifier
{
    public static void VerifyCurrentImporterReproduction()
    {
        const string fixtureFolder = "Assets/StudioImport/FixtureCar";
        const string prefabFolder = "Assets/StudioPrefabs";
        AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
        StudioAutoPrefabImporter.RebuildAllStudioPrefabs();

        var glbPaths = Directory.GetFiles(fixtureFolder, "*.glb").OrderBy(x => x).ToArray();
        var imported = glbPaths.Select(path => AssetDatabase.LoadAssetAtPath<GameObject>(path.Replace('\\', '/'))).ToArray();
        var prefabGuids = AssetDatabase.FindAssets("t:Prefab", new[] { prefabFolder });
        var prefabPaths = prefabGuids.Select(AssetDatabase.GUIDToAssetPath).ToArray();
        var prefabs = prefabPaths.Select(path => AssetDatabase.LoadAssetAtPath<GameObject>(path)).Where(x => x != null).ToArray();
        int lodGroupCount = prefabs.Sum(prefab => prefab.GetComponentsInChildren<LODGroup>(true).Length);
        int importedRendererCount = imported.Where(x => x != null).Sum(x => x.GetComponentsInChildren<Renderer>(true).Length);
        int prefabRendererCount = prefabs.Sum(x => x.GetComponentsInChildren<Renderer>(true).Length);
        int prefabMeshColliderCount = prefabs.Sum(x => x.GetComponentsInChildren<MeshCollider>(true).Length);
        string metadataPath = Path.Combine(fixtureFolder, "fixture_car_lod_metadata.json");
        bool metadataPresent = File.Exists(metadataPath);
        bool everyGlbImported = imported.Length >= 4 && imported.All(x => x != null);
        bool currentGapReproduced = everyGlbImported && importedRendererCount > 0 && metadataPresent && lodGroupCount == 0;

        string report = JsonUtility.ToJson(new Report
        {
            glbCount = glbPaths.Length,
            importedGlbCount = imported.Count(x => x != null),
            prefabCount = prefabs.Length,
            lodGroupCount = lodGroupCount,
            importedRendererCount = importedRendererCount,
            prefabRendererCount = prefabRendererCount,
            prefabMeshColliderCount = prefabMeshColliderCount,
            metadataPresent = metadataPresent,
            currentGapReproduced = currentGapReproduced,
            prefabPaths = string.Join(";", prefabPaths)
        }, true);
        Directory.CreateDirectory("Logs");
        File.WriteAllText("Logs/lod_import_verification.json", report);
        Debug.Log("LOD_IMPORT_VERIFICATION " + report);
        if (!currentGapReproduced)
            throw new Exception("Could not reproduce the current Unity LOD metadata/LODGroup integration gap.");
    }

    private const string RuntimeSelectionSessionKey = "GamesDevStudio.LOD.RuntimeSelectionReportPath";
    private static string runtimeSelectionReportPath;
    private static double runtimeSelectionDeadline;

    [InitializeOnLoadMethod]
    private static void RestoreRuntimeSelectionPollingAfterDomainReload()
    {
        string pendingPath = SessionState.GetString(RuntimeSelectionSessionKey, string.Empty);
        if (string.IsNullOrEmpty(pendingPath))
            return;

        runtimeSelectionReportPath = pendingPath;
        runtimeSelectionDeadline = EditorApplication.timeSinceStartup + 90.0;
        SessionState.SetString(RuntimeSelectionSessionKey, runtimeSelectionReportPath);
        EditorApplication.update -= PollForRuntimeSelectionReport;
        EditorApplication.update += PollForRuntimeSelectionReport;
    }

    public static void StartPlayModeVerification()
    {
        string projectRoot = Directory.GetParent(Application.dataPath).FullName;
        runtimeSelectionReportPath = Path.Combine(projectRoot, "Logs", "lod_runtime_selection_verification.json");
        string previewDirectory = Path.Combine(projectRoot, "Logs", "LODVisual", "Runtime");
        Directory.CreateDirectory(Path.GetDirectoryName(runtimeSelectionReportPath));
        Directory.CreateDirectory(previewDirectory);
        if (File.Exists(runtimeSelectionReportPath))
            File.Delete(runtimeSelectionReportPath);

        var prefab = AssetDatabase.LoadAssetAtPath<GameObject>("Assets/StudioPrefabs/FixtureCar_LODGroup.prefab");
        if (prefab == null)
            throw new Exception("LODGroup prototype prefab is missing. Run VerifyLODGroupPrototype first.");

        EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var instance = PrefabUtility.InstantiatePrefab(prefab) as GameObject;
        if (instance == null)
            throw new Exception("Could not instantiate the LODGroup prototype into a runtime test scene.");

        var cameraObject = new GameObject("LODPlayModeProbeCamera");
        var camera = cameraObject.AddComponent<Camera>();
        camera.enabled = false;
        var probeObject = new GameObject("LODGroupPlayModeProbe");
        var probe = probeObject.AddComponent<LODGroupPlayModeProbe>();
        probe.target = instance.GetComponent<LODGroup>();
        probe.probeCamera = camera;
        probe.reportPath = runtimeSelectionReportPath;
        probe.previewDirectory = previewDirectory;

        if (probe.target == null)
            throw new Exception("Instantiated prototype does not contain an LODGroup.");

        runtimeSelectionDeadline = EditorApplication.timeSinceStartup + 90.0;
        EditorApplication.update -= PollForRuntimeSelectionReport;
        EditorApplication.update += PollForRuntimeSelectionReport;
        EditorApplication.isPlaying = true;
        Debug.Log("LOD runtime selection probe entered Play Mode.");
    }

    private static void PollForRuntimeSelectionReport()
    {
        if (!string.IsNullOrEmpty(runtimeSelectionReportPath) && File.Exists(runtimeSelectionReportPath))
        {
            EditorApplication.update -= PollForRuntimeSelectionReport;
            SessionState.EraseString(RuntimeSelectionSessionKey);
            string projectRoot = Directory.GetParent(Application.dataPath).FullName;
            string prototypeReportPath = Path.Combine(projectRoot, "Logs", "lod_group_prototype_verification.json");
            var runtime = JsonUtility.FromJson<RuntimeSelectionReport>(
                File.ReadAllText(runtimeSelectionReportPath));
            if (runtime == null)
                runtime = new RuntimeSelectionReport { errors = "Runtime selection report could not be parsed." };

            PrototypeReport prototype = File.Exists(prototypeReportPath)
                ? JsonUtility.FromJson<PrototypeReport>(File.ReadAllText(prototypeReportPath))
                : new PrototypeReport();
            prototype.automaticLodSelectionVerified = runtime.automaticLodSelectionVerified;
            prototype.automaticLodSelectionEvidence = runtime.evidence;
            prototype.visualLodSwitchingVerified = runtime.visualLodSwitchingVerified;
            prototype.visualVerificationRequired = !runtime.visualLodSwitchingVerified;
            prototype.visualPreviewPaths = runtime.previewPaths;
            prototype.visualPreviewNonBackgroundPixels = runtime.nonBackgroundPixels;
            prototype.visualCaptureErrors = runtime.errors;
            prototype.qualityLevel = runtime.qualityLevel;
            prototype.qualityName = runtime.qualityName;
            prototype.lodBias = runtime.lodBias;
            prototype.currentGapResolvedInPrototype = prototype.lodGroupCount == 1 &&
                prototype.lodLevelCount == 3 &&
                prototype.lodRendererSetsValid &&
                prototype.transitionThresholdsValid &&
                prototype.lodBoundsValid &&
                prototype.colliderNamesMatchMetadata &&
                prototype.convexTriangleLimitOk &&
                prototype.colliderCookingOk &&
                prototype.colliderBoundsMatchLod0 &&
                runtime.visualLodSwitchingVerified;

            File.WriteAllText(prototypeReportPath, JsonUtility.ToJson(prototype, true));
            Debug.Log("LOD_RUNTIME_SELECTION_VERIFICATION " + File.ReadAllText(runtimeSelectionReportPath));
            Debug.Log("LOD_GROUP_FINAL_VERIFICATION " + JsonUtility.ToJson(prototype, true));
            EditorApplication.Exit(runtime.ok ? 0 : 1);
            return;
        }

        if (EditorApplication.timeSinceStartup > runtimeSelectionDeadline)
        {
            EditorApplication.update -= PollForRuntimeSelectionReport;
            SessionState.EraseString(RuntimeSelectionSessionKey);
            Debug.LogError("LOD runtime selection verification timed out without producing its report.");
            EditorApplication.Exit(2);
        }
    }

    public static void VerifyLODGroupPrototype()
    {
        string prefabPath = StudioLODGroupPrototype.BuildFixturePrefab();
        var prefabAsset = AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath);
        if (prefabAsset == null)
            throw new Exception("Prototype prefab was not loadable after save: " + prefabPath);

        var metadataAsset = AssetDatabase.LoadAssetAtPath<TextAsset>(
            "Assets/StudioImport/FixtureCar/fixture_car_lod_metadata.json");
        var metadata = metadataAsset == null ? null : JsonUtility.FromJson<Metadata>(metadataAsset.text);
        if (metadata == null || metadata.lods == null || metadata.colliders == null)
            throw new Exception("LOD/UCX metadata could not be loaded by the verifier.");

        var instance = PrefabUtility.InstantiatePrefab(prefabAsset) as GameObject;
        if (instance == null)
            throw new Exception("Prototype prefab could not be instantiated for world-space validation.");
        try
        {
            Physics.SyncTransforms();
            var groups = instance.GetComponentsInChildren<LODGroup>(true);
        var lods = groups.Length == 1 ? groups[0].GetLODs() : Array.Empty<LOD>();
        var renderers = instance.GetComponentsInChildren<Renderer>(true);
        var colliders = instance.GetComponentsInChildren<MeshCollider>(true);
        var metadataLevels = metadata.lods.GroupBy(entry => entry.level).OrderBy(group => group.Key).ToArray();

        bool rendererCountsMatch = groups.Length == 1 && lods.Length == metadataLevels.Length;
        bool thresholdsMatch = rendererCountsMatch;
        bool rendererSetsValid = rendererCountsMatch;
        for (int index = 0; rendererCountsMatch && index < lods.Length; index++)
        {
            int expectedRendererCount = metadataLevels[index].Count();
            if (lods[index].renderers == null || lods[index].renderers.Length != expectedRendererCount ||
                lods[index].renderers.Any(renderer => renderer == null) ||
                lods[index].renderers.Distinct().Count() != lods[index].renderers.Length)
                rendererSetsValid = false;

            float expectedThreshold = index + 1 < metadataLevels.Length
                ? metadataLevels[index + 1].First().screen_relative_size
                : 0f;
            if (!Mathf.Approximately(lods[index].screenRelativeTransitionHeight, expectedThreshold))
                thresholdsMatch = false;
        }

        bool boundsValid = groups.Length == 1 && IsFinitePositiveBounds(groups[0].localReferencePoint, groups[0].size);
        var colliderNames = colliders.Select(collider => collider.name).OrderBy(name => name, StringComparer.Ordinal).ToArray();
        var expectedColliderNames = metadata.colliders.OrderBy(name => name, StringComparer.Ordinal).ToArray();
        bool colliderNamesMatch = colliderNames.SequenceEqual(expectedColliderNames, StringComparer.Ordinal);

        var colliderTriangleCounts = colliders.Select(collider => new
        {
            collider.name,
            triangles = collider.sharedMesh == null ? 0L : collider.sharedMesh.triangles.LongLength / 3L
        }).ToArray();
        const long maxUnityConvexTriangles = 255L;
        bool convexTriangleLimitOk = colliderTriangleCounts.All(item => item.triangles > 0 &&
            item.triangles <= maxUnityConvexTriangles);
        bool convexCollidersValid = colliders.Length == metadata.colliders.Length &&
            colliders.All(collider => collider.enabled && collider.convex && collider.sharedMesh != null);

        var cookingErrors = new System.Collections.Generic.List<string>();
        foreach (var collider in colliders)
        {
            if (collider.sharedMesh == null)
            {
                cookingErrors.Add(collider.name + ":missing sharedMesh");
                continue;
            }

            try
            {
                Physics.BakeMesh(
                    collider.sharedMesh.GetEntityId(),
                    collider.convex,
                    collider.cookingOptions);
            }
            catch (Exception exception)
            {
                cookingErrors.Add(collider.name + ":" + exception.GetType().Name + ":" + exception.Message);
            }
        }
        bool colliderCookingOk = cookingErrors.Count == 0;

        var boundsDeltas = new System.Collections.Generic.List<string>();
        bool colliderBoundsMatchLod0 = true;
        foreach (var lod0Entry in metadata.lods.Where(entry => entry.level == 0))
        {
            string meshRootName = lod0Entry.mesh_name + "_LOD0";
            var lod0Root = instance.transform.Find("LOD0/" + meshRootName);
            var sourceRenderers = lod0Root == null
                ? Array.Empty<Renderer>()
                : lod0Root.GetComponentsInChildren<Renderer>(true);
            var sourceBounds = TryUnionBounds(sourceRenderers);

            string colliderBase = lod0Entry.mesh_name;
            var matchingColliders = colliders.Where(collider =>
                string.Equals(GetColliderBaseName(collider.name), colliderBase, StringComparison.Ordinal)).ToArray();
            // MeshCollider is not a Renderer; compute its world bounds separately.
            Bounds? source = sourceBounds;
            Bounds? collision = TryUnionColliderBounds(matchingColliders);
            if (!source.HasValue || !collision.HasValue)
            {
                colliderBoundsMatchLod0 = false;
                boundsDeltas.Add(colliderBase + ":missing source or UCX bounds");
                continue;
            }

            float delta = MaxBoundsDelta(source.Value, collision.Value);
            boundsDeltas.Add(colliderBase + ":" + delta.ToString("0.######") + "m");
            if (delta > 0.01f)
                colliderBoundsMatchLod0 = false;
        }

        var visualEvidence = groups.Length == 1
            ? CaptureVisualEvidence(instance, groups[0], lods)
            : new VisualEvidence();

        bool structuralOk = groups.Length == 1 &&
            lods.Length == metadataLevels.Length &&
            metadataLevels.Length >= 2 &&
            rendererSetsValid &&
            thresholdsMatch &&
            boundsValid &&
            colliderNamesMatch &&
            convexCollidersValid &&
            convexTriangleLimitOk &&
            colliderCookingOk &&
            colliderBoundsMatchLod0;

        var report = new PrototypeReport
        {
            prefabPath = prefabPath,
            lodGroupCount = groups.Length,
            lodLevelCount = lods.Length,
            rendererCount = renderers.Length,
            rendererCountsPerLod = string.Join(",", lods.Select(lod => lod.renderers == null ? 0 : lod.renderers.Length)),
            transitionHeights = string.Join(",", lods.Select(lod => lod.screenRelativeTransitionHeight.ToString("0.###"))),
            lodRendererSetsValid = rendererSetsValid,
            transitionThresholdsValid = thresholdsMatch,
            lodBoundsValid = boundsValid,
            meshColliderCount = colliders.Length,
            convexColliderCount = colliders.Count(collider => collider.convex && collider.sharedMesh != null),
            colliderNames = string.Join(",", colliderNames),
            colliderNamesMatchMetadata = colliderNamesMatch,
            colliderTriangleCounts = string.Join(",", colliderTriangleCounts.Select(item => item.name + ":" + item.triangles)),
            convexTriangleLimitOk = convexTriangleLimitOk,
            colliderCookingOk = colliderCookingOk,
            colliderCookingErrors = string.Join(" | ", cookingErrors),
            colliderBoundsMatchLod0 = colliderBoundsMatchLod0,
            colliderBoundsDeltas = string.Join(",", boundsDeltas),
            visualLodSwitchingVerified = false,
            visualVerificationRequired = true,
            automaticLodSelectionVerified = visualEvidence.automaticLodSelectionVerified,
            automaticLodSelectionEvidence = string.Join(" | ", visualEvidence.automaticLodSelectionEvidence),
            visualPreviewPaths = string.Join(",", visualEvidence.previewPaths),
            visualPreviewNonBackgroundPixels = string.Join(",", visualEvidence.previewNonBackgroundPixels),
            visualCaptureErrors = string.Join(" | ", visualEvidence.errors),
            currentGapResolvedInPrototype = structuralOk && visualEvidence.previewsRendered &&
                visualEvidence.automaticLodSelectionVerified
        };

        Directory.CreateDirectory("Logs");
        File.WriteAllText("Logs/lod_group_prototype_verification.json", JsonUtility.ToJson(report, true));
        Debug.Log("LOD_GROUP_PROTOTYPE_VERIFICATION " + JsonUtility.ToJson(report, true));
        if (!structuralOk)
            throw new Exception("LODGroup/UCX prototype failed one or more structural assertions.");
        }
        finally
        {
            UnityEngine.Object.DestroyImmediate(instance);
        }
    }

    private static VisualEvidence CaptureVisualEvidence(GameObject instance, LODGroup group, LOD[] lods)
    {
        var evidence = new VisualEvidence();
        GameObject cameraObject = null;
        GameObject lightObject = null;
        Material previewMaterial = null;
        RenderTexture renderTexture = null;
        Texture2D image = null;
        var previousActive = RenderTexture.active;
        var background = new Color32(18, 22, 30, 255);

        try
        {
            Shader shader = Shader.Find("Universal Render Pipeline/Lit") ??
                Shader.Find("Standard") ?? Shader.Find("Diffuse");
            if (shader == null)
            {
                evidence.errors.Add("No supported preview shader was found.");
                return evidence;
            }

            previewMaterial = new Material(shader);
            if (previewMaterial.HasProperty("_BaseColor"))
                previewMaterial.SetColor("_BaseColor", new Color(0.68f, 0.72f, 0.78f, 1f));
            if (previewMaterial.HasProperty("_Color"))
                previewMaterial.SetColor("_Color", new Color(0.68f, 0.72f, 0.78f, 1f));

            foreach (var renderer in instance.GetComponentsInChildren<Renderer>(true))
            {
                var materials = renderer.sharedMaterials;
                if (materials == null || materials.Length == 0)
                    materials = new[] { previewMaterial };
                else
                    for (int index = 0; index < materials.Length; index++)
                        materials[index] = previewMaterial;
                renderer.sharedMaterials = materials;
            }

            cameraObject = new GameObject("LODVisualEvidenceCamera");
            var camera = cameraObject.AddComponent<Camera>();
            camera.enabled = false;
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = background;
            camera.fieldOfView = 42f;
            camera.aspect = 1f;
            camera.nearClipPlane = 0.01f;
            camera.farClipPlane = 1000f;
            camera.useOcclusionCulling = false;
            camera.cullingMask = ~0;

            lightObject = new GameObject("LODVisualEvidenceLight");
            var light = lightObject.AddComponent<Light>();
            light.type = LightType.Directional;
            light.intensity = 1.25f;
            lightObject.transform.rotation = Quaternion.Euler(38f, -28f, 0f);

            renderTexture = new RenderTexture(512, 512, 24, RenderTextureFormat.ARGB32);
            renderTexture.Create();
            camera.targetTexture = renderTexture;
            image = new Texture2D(512, 512, TextureFormat.RGB24, false);

            var groupRenderers = instance.GetComponentsInChildren<Renderer>(true);
            var groupBounds = TryUnionBounds(groupRenderers);
            if (!groupBounds.HasValue)
                throw new InvalidOperationException("LODGroup has no renderer bounds for visual evidence.");
            Bounds bounds = groupBounds.Value;
            Vector3 center = bounds.center;
            Vector3 direction = new Vector3(3f, 2f, 4f).normalized;
            float fovRadians = camera.fieldOfView * Mathf.Deg2Rad;
            float previewDistance = Mathf.Max(
                bounds.extents.magnitude * 2.8f,
                group.size / (2f * Mathf.Tan(fovRadians * 0.5f) * 0.7f));

            camera.transform.position = center + direction * previewDistance;
            camera.transform.LookAt(center);

            for (int index = 0; index < lods.Length; index++)
            {
                group.ForceLOD(index);
                Physics.SyncTransforms();
                camera.Render();
                RenderTexture.active = renderTexture;
                image.ReadPixels(new Rect(0, 0, 512, 512), 0, 0);
                image.Apply(false, false);

                byte[] png = image.EncodeToPNG();
                string relativePath = "Logs/LODVisual/fixture_lod" + index + ".png";
                string projectRoot = Directory.GetParent(Application.dataPath).FullName;
                string fullPath = Path.GetFullPath(Path.Combine(projectRoot, relativePath));
                Directory.CreateDirectory(Path.GetDirectoryName(fullPath));
                File.WriteAllBytes(fullPath, png);

                int visiblePixels = CountNonBackgroundPixels(image.GetPixels32(), background);
                evidence.previewPaths.Add(relativePath.Replace('\\', '/'));
                evidence.previewNonBackgroundPixels.Add(visiblePixels.ToString());
                if (visiblePixels < 50)
                    evidence.errors.Add("LOD" + index + " preview rendered fewer than 50 foreground pixels.");
            }
            evidence.previewsRendered = evidence.previewPaths.Count == lods.Length &&
                evidence.previewNonBackgroundPixels.All(value => int.TryParse(value, out int count) && count >= 50);

            var targetHeights = new[] { 0.75f, 0.375f, 0.125f };
            bool autoSelectionOk = lods.Length == targetHeights.Length;
            for (int expectedLod = 0; expectedLod < targetHeights.Length && expectedLod < lods.Length; expectedLod++)
            {
                group.ForceLOD(-1);
                float targetHeight = targetHeights[expectedLod];
                float distance = group.size / (2f * Mathf.Tan(fovRadians * 0.5f) * targetHeight);
                camera.transform.position = center + direction * distance;
                camera.transform.LookAt(center);
                Physics.SyncTransforms();
                camera.Render();

                var visibleCounts = lods.Select(lod => lod.renderers == null
                    ? 0
                    : lod.renderers.Count(renderer => renderer != null && renderer.isVisible)).ToArray();
                bool expectedVisible = visibleCounts[expectedLod] == lods[expectedLod].renderers.Length;
                bool otherLevelsHidden = visibleCounts.Where((count, index) => index != expectedLod).All(count => count == 0);
                bool pass = expectedVisible && otherLevelsHidden;
                autoSelectionOk &= pass;
                evidence.automaticLodSelectionEvidence.Add(
                    targetHeight.ToString("0.###") + "->LOD" + expectedLod +
                    " visible=[" + string.Join(",", visibleCounts) + "] " + (pass ? "PASS" : "FAIL"));
            }
            evidence.automaticLodSelectionVerified = autoSelectionOk;
            if (!autoSelectionOk)
                evidence.errors.Add("Automatic camera-distance LOD selection did not match the expected levels.");

            group.ForceLOD(-1);
        }
        catch (Exception exception)
        {
            evidence.errors.Add(exception.GetType().Name + ": " + exception.Message);
        }
        finally
        {
            RenderTexture.active = previousActive;
            if (image != null)
                UnityEngine.Object.DestroyImmediate(image);
            if (renderTexture != null)
            {
                renderTexture.Release();
                UnityEngine.Object.DestroyImmediate(renderTexture);
            }
            if (previewMaterial != null)
                UnityEngine.Object.DestroyImmediate(previewMaterial);
            if (cameraObject != null)
                UnityEngine.Object.DestroyImmediate(cameraObject);
            if (lightObject != null)
                UnityEngine.Object.DestroyImmediate(lightObject);
            group.ForceLOD(-1);
        }

        return evidence;
    }

    private static int CountNonBackgroundPixels(Color32[] pixels, Color32 background)
    {
        int count = 0;
        foreach (var pixel in pixels)
        {
            int delta = Mathf.Abs(pixel.r - background.r) +
                Mathf.Abs(pixel.g - background.g) +
                Mathf.Abs(pixel.b - background.b);
            if (delta > 18)
                count++;
        }
        return count;
    }

    private sealed class VisualEvidence
    {
        public bool previewsRendered;
        public bool automaticLodSelectionVerified;
        public readonly System.Collections.Generic.List<string> previewPaths =
            new System.Collections.Generic.List<string>();
        public readonly System.Collections.Generic.List<string> previewNonBackgroundPixels =
            new System.Collections.Generic.List<string>();
        public readonly System.Collections.Generic.List<string> automaticLodSelectionEvidence =
            new System.Collections.Generic.List<string>();
        public readonly System.Collections.Generic.List<string> errors =
            new System.Collections.Generic.List<string>();
    }

    private static string GetColliderBaseName(string colliderName)
    {
        if (string.IsNullOrEmpty(colliderName) || !colliderName.StartsWith("UCX_", StringComparison.Ordinal))
            return string.Empty;

        string baseName = colliderName.Substring(4);
        int suffix = baseName.LastIndexOf('_');
        if (suffix >= 0 && baseName.Length - suffix - 1 == 2 &&
            int.TryParse(baseName.Substring(suffix + 1), out _))
            baseName = baseName.Substring(0, suffix);
        return baseName;
    }

    private static Bounds? TryUnionBounds(Renderer[] renderers)
    {
        if (renderers == null || renderers.Length == 0)
            return null;
        Bounds bounds = renderers[0].bounds;
        for (int index = 1; index < renderers.Length; index++)
            bounds.Encapsulate(renderers[index].bounds);
        return bounds;
    }

    private static Bounds? TryUnionColliderBounds(MeshCollider[] colliders)
    {
        if (colliders == null || colliders.Length == 0)
            return null;
        Bounds bounds = colliders[0].bounds;
        for (int index = 1; index < colliders.Length; index++)
            bounds.Encapsulate(colliders[index].bounds);
        return bounds;
    }

    private static float MaxBoundsDelta(Bounds a, Bounds b)
    {
        Vector3 minDelta = a.min - b.min;
        Vector3 maxDelta = a.max - b.max;
        return Mathf.Max(
            Mathf.Abs(minDelta.x), Mathf.Abs(minDelta.y), Mathf.Abs(minDelta.z),
            Mathf.Abs(maxDelta.x), Mathf.Abs(maxDelta.y), Mathf.Abs(maxDelta.z));
    }

    private static bool IsFinitePositiveBounds(Vector3 center, float size)
    {
        return IsFinite(center.x) && IsFinite(center.y) && IsFinite(center.z) &&
            IsFinite(size) && size > 0f;
    }

    private static bool IsFinite(float value)
    {
        return !float.IsNaN(value) && !float.IsInfinity(value);
    }

    [Serializable]
    private sealed class Metadata
    {
        public LODEntry[] lods = Array.Empty<LODEntry>();
        public string[] colliders = Array.Empty<string>();
    }

    [Serializable]
    private sealed class LODEntry
    {
        public int level;
        public string file;
        public float screen_relative_size;
        public string mesh_name;
    }

    [Serializable]
    private sealed class Report
    {
        public int glbCount;
        public int importedGlbCount;
        public int prefabCount;
        public int lodGroupCount;
        public int importedRendererCount;
        public int prefabRendererCount;
        public int prefabMeshColliderCount;
        public bool metadataPresent;
        public bool currentGapReproduced;
        public string prefabPaths;
    }

    [Serializable]
    private sealed class RuntimeSelectionReport
    {
        public bool ok;
        public bool automaticLodSelectionVerified;
        public bool visualLodSwitchingVerified;
        public string evidence;
        public string previewPaths;
        public string nonBackgroundPixels;
        public string errors;
        public float lodBias;
        public int qualityLevel;
        public string qualityName;
    }

    [Serializable]
    private sealed class PrototypeReport
    {
        public string prefabPath;
        public int lodGroupCount;
        public int lodLevelCount;
        public int rendererCount;
        public string rendererCountsPerLod;
        public string transitionHeights;
        public bool lodRendererSetsValid;
        public bool transitionThresholdsValid;
        public bool lodBoundsValid;
        public int meshColliderCount;
        public int convexColliderCount;
        public string colliderNames;
        public bool colliderNamesMatchMetadata;
        public string colliderTriangleCounts;
        public bool convexTriangleLimitOk;
        public bool colliderCookingOk;
        public string colliderCookingErrors;
        public bool colliderBoundsMatchLod0;
        public string colliderBoundsDeltas;
        public bool visualLodSwitchingVerified;
        public bool visualVerificationRequired;
        public bool automaticLodSelectionVerified;
        public string automaticLodSelectionEvidence;
        public string visualPreviewPaths;
        public string visualPreviewNonBackgroundPixels;
        public string visualCaptureErrors;
        public float lodBias;
        public int qualityLevel;
        public string qualityName;
        public bool currentGapResolvedInPrototype;
    }
}
