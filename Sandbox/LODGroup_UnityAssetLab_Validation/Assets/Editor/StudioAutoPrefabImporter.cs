using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;

namespace GamesDevStudio.Editor
{
    /// <summary>
    /// Builds safe Unity prefabs from StudioImport. When a matching LOD metadata
    /// sidecar and all referenced GLBs exist, it creates a real LODGroup prefab
    /// and imports UCX colliders from the combined *_prep.glb bundle.
    /// Existing unmarked prefabs are never overwritten.
    /// </summary>
    public class StudioAutoPrefabImporter : AssetPostprocessor
    {
        private const string ImportRoot = "Assets/StudioImport/";
        private const string PrefabRoot = "Assets/StudioPrefabs";
        private const string GeneratedMarker = "GamesDevStudio.AutoPrefab.v1;";
        private static readonly HashSet<string> PendingPrefabPaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private static bool buildScheduled;

        [Serializable]
        private sealed class LODMetadata
        {
            public LODEntry[] lods = Array.Empty<LODEntry>();
            public string[] colliders = Array.Empty<string>();
        }

        [Serializable]
        private sealed class LODEntry
        {
            public int level;
            public string file = string.Empty;
            public float screen_relative_size;
            public string mesh_name = string.Empty;
        }

        static void OnPostprocessAllAssets(
            string[] importedAssets,
            string[] deletedAssets,
            string[] movedAssets,
            string[] movedFromAssetPaths)
        {
            foreach (string assetPath in importedAssets)
            {
                string normalized = NormalizeAssetPath(assetPath);
                if (!normalized.StartsWith(ImportRoot, StringComparison.OrdinalIgnoreCase))
                    continue;

                if (IsMetadataFile(normalized))
                {
                    QueuePrefabBuild(GetPrepPathFromMetadata(normalized));
                    continue;
                }

                if (!IsModelFile(normalized))
                    continue;

                if (IsLODFile(normalized))
                {
                    QueuePrepPathsReferencingLOD(normalized);
                    continue;
                }

                QueuePrefabBuild(normalized);
            }
        }

        [MenuItem("Games-dev Studio/Rebuild Prefabs From StudioImport")]
        public static void RebuildAllStudioPrefabs()
        {
            if (!Directory.Exists(ToAbsolutePath(ImportRoot)))
            {
                Debug.LogWarning("[Games-dev Studio] Assets/StudioImport does not exist yet.");
                return;
            }

            string[] guids = AssetDatabase.FindAssets("t:GameObject", new[] { ImportRoot.TrimEnd('/') });
            int created = 0;
            int skipped = 0;
            foreach (string guid in guids)
            {
                string path = NormalizeAssetPath(AssetDatabase.GUIDToAssetPath(guid));
                if (!IsModelFile(path) || IsLODFile(path))
                    continue;

                if (CreatePrefabForModel(path))
                    created++;
                else
                    skipped++;
            }

            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh();
            Debug.Log($"[Games-dev Studio] Prefab rebuild complete. Created/updated: {created}; skipped or blocked: {skipped}.");
        }

        private static void QueuePrefabBuild(string assetPath)
        {
            if (string.IsNullOrWhiteSpace(assetPath))
                return;

            PendingPrefabPaths.Add(NormalizeAssetPath(assetPath));
            if (buildScheduled)
                return;

            buildScheduled = true;
            EditorApplication.delayCall += ProcessPendingPrefabBuilds;
        }

        private static void ProcessPendingPrefabBuilds()
        {
            buildScheduled = false;
            string[] pending = PendingPrefabPaths.ToArray();
            PendingPrefabPaths.Clear();

            foreach (string path in pending)
            {
                if (IsMetadataFile(path))
                {
                    CreatePrefabForModel(GetPrepPathFromMetadata(path));
                }
                else if (IsModelFile(path) && !IsLODFile(path))
                {
                    CreatePrefabForModel(path);
                }
            }

            AssetDatabase.SaveAssets();
        }

        private static void QueuePrepPathsReferencingLOD(string lodAssetPath)
        {
            string folder = Path.GetDirectoryName(lodAssetPath);
            if (string.IsNullOrEmpty(folder))
                return;

            string absoluteFolder = ToAbsolutePath(folder);
            if (!Directory.Exists(absoluteFolder))
                return;

            foreach (string metadataFile in Directory.GetFiles(absoluteFolder, "*_lod_metadata.json"))
            {
                string metadataPath = NormalizeAssetPath(Path.Combine(folder, Path.GetFileName(metadataFile)));
                LODMetadata metadata = ReadMetadata(metadataPath);
                if (metadata == null || metadata.lods == null)
                    continue;

                if (metadata.lods.Any(entry => entry != null &&
                    string.Equals(entry.file, Path.GetFileName(lodAssetPath), StringComparison.OrdinalIgnoreCase)))
                {
                    QueuePrefabBuild(GetPrepPathFromMetadata(metadataPath));
                }
            }
        }

        private static bool CreatePrefabForModel(string modelAssetPath)
        {
            modelAssetPath = NormalizeAssetPath(modelAssetPath);
            if (!IsModelFile(modelAssetPath) || IsLODFile(modelAssetPath))
                return false;

            GameObject modelObj = AssetDatabase.LoadAssetAtPath<GameObject>(modelAssetPath);
            if (modelObj == null)
                return false;

            if (!AssetDatabase.IsValidFolder(PrefabRoot))
                AssetDatabase.CreateFolder("Assets", "StudioPrefabs");

            string folderName = Path.GetFileName(Path.GetDirectoryName(modelAssetPath) ?? "Asset");
            string safeName = string.IsNullOrEmpty(folderName)
                ? Path.GetFileNameWithoutExtension(modelAssetPath)
                : folderName;

            if (IsPrepFile(modelAssetPath))
            {
                string metadataPath = GetMetadataPathForPrep(modelAssetPath);
                bool metadataFileExists = !string.IsNullOrEmpty(metadataPath) && File.Exists(ToAbsolutePath(metadataPath));
                TextAsset metadataAsset = AssetDatabase.LoadAssetAtPath<TextAsset>(metadataPath);
                if (metadataFileExists && metadataAsset == null)
                {
                    Debug.LogWarning("[Games-dev Studio] LOD metadata exists but is not imported yet; waiting before building: " + metadataPath);
                    return false;
                }
                if (metadataAsset != null)
                {
                    LODMetadata metadata = ReadMetadata(metadataPath);
                    if (metadata == null)
                    {
                        Debug.LogError("[Games-dev Studio] Invalid LOD metadata; refusing simple-prefab fallback: " + metadataPath);
                        return false;
                    }

                    if (metadata.lods != null && metadata.lods.Select(entry => entry.level).Distinct().Count() >= 2)
                        return CreateLODGroupPrefab(modelAssetPath, metadataPath, safeName, metadata);
                }
            }

            return CreateSimplePrefab(modelAssetPath, modelObj, safeName);
        }

        private static bool CreateSimplePrefab(string sourceAssetPath, GameObject modelObj, string safeName)
        {
            string prefabPath = $"{PrefabRoot}/{safeName}.prefab";
            if (!CanUpdateGeneratedPrefab(prefabPath, sourceAssetPath))
                return false;

            GameObject instance = PrefabUtility.InstantiatePrefab(modelObj) as GameObject;
            if (instance == null)
                return false;

            try
            {
                instance.name = safeName;
                GameObject prefab = PrefabUtility.SaveAsPrefabAsset(instance, prefabPath);
                if (prefab == null)
                {
                    Debug.LogError("[Games-dev Studio] Unity failed to save Prefab: " + prefabPath);
                    return false;
                }

                SetGeneratedMarker(prefabPath, sourceAssetPath, string.Empty);
                Debug.Log("[Games-dev Studio] Auto-created/updated Prefab: " + prefabPath);
                return true;
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(instance);
            }
        }

        private static bool CreateLODGroupPrefab(
            string prepAssetPath,
            string metadataPath,
            string safeName,
            LODMetadata metadata)
        {
            string prefabPath = $"{PrefabRoot}/{safeName}_LODGroup.prefab";
            if (!CanUpdateGeneratedPrefab(prefabPath, prepAssetPath))
                return false;

            GameObject root = new GameObject(safeName);
            GameObject colliderInstance = null;

            try
            {
                LODEntry[][] levelEntries = ValidateAndGroupMetadata(prepAssetPath, metadata);
                var renderersByLevel = new List<Renderer[]>();

                for (int index = 0; index < levelEntries.Length; index++)
                {
                    int levelNumber = index;
                    GameObject levelRoot = new GameObject("LOD" + levelNumber);
                    levelRoot.transform.SetParent(root.transform, false);
                    var levelRenderers = new List<Renderer>();

                    foreach (LODEntry entry in levelEntries[index])
                    {
                        string modelPath = NormalizeAssetPath(Path.Combine(Path.GetDirectoryName(prepAssetPath), entry.file));
                        GameObject model = AssetDatabase.LoadAssetAtPath<GameObject>(modelPath);
                        if (model == null)
                            throw new InvalidOperationException("LOD model was not imported: " + modelPath);

                        GameObject instance = PrefabUtility.InstantiatePrefab(model) as GameObject;
                        if (instance == null)
                            throw new InvalidOperationException("Could not instantiate LOD model: " + modelPath);

                        instance.name = entry.mesh_name + "_LOD" + levelNumber;
                        instance.transform.SetParent(levelRoot.transform, false);

                        Renderer[] renderers = instance.GetComponentsInChildren<Renderer>(true);
                        if (renderers.Length == 0)
                            throw new InvalidOperationException("LOD model has no renderers: " + modelPath);
                        levelRenderers.AddRange(renderers);
                    }

                    renderersByLevel.Add(levelRenderers.ToArray());
                }

                var lods = new LOD[levelEntries.Length];
                for (int index = 0; index < levelEntries.Length; index++)
                {
                    float transitionHeight = index + 1 < levelEntries.Length
                        ? levelEntries[index + 1][0].screen_relative_size
                        : 0f;
                    lods[index] = new LOD(transitionHeight, renderersByLevel[index]);
                }

                LODGroup lodGroup = root.AddComponent<LODGroup>();
                lodGroup.SetLODs(lods);
                lodGroup.RecalculateBounds();

                if (metadata.colliders != null && metadata.colliders.Length > 0)
                {
                    GameObject colliderSource = AssetDatabase.LoadAssetAtPath<GameObject>(prepAssetPath);
                    if (colliderSource == null)
                        throw new InvalidOperationException("Combined prep GLB was not imported: " + prepAssetPath);

                    colliderInstance = PrefabUtility.InstantiatePrefab(colliderSource) as GameObject;
                    if (colliderInstance == null)
                        throw new InvalidOperationException("Could not instantiate combined prep GLB.");

                    MeshFilter[] sourceFilters = colliderInstance.GetComponentsInChildren<MeshFilter>(true)
                        .Where(filter => filter.gameObject.name.StartsWith("UCX_", StringComparison.Ordinal))
                        .ToArray();
                    var sourceNames = new HashSet<string>(sourceFilters.Select(filter => filter.gameObject.name), StringComparer.Ordinal);
                    var expectedNames = new HashSet<string>(metadata.colliders, StringComparer.Ordinal);
                    if (!sourceNames.SetEquals(expectedNames))
                        throw new InvalidOperationException("UCX collider names in prep GLB do not match LOD metadata.");

                    foreach (string colliderName in metadata.colliders)
                    {
                        MeshFilter[] matches = sourceFilters
                            .Where(filter => string.Equals(filter.gameObject.name, colliderName, StringComparison.Ordinal))
                            .ToArray();
                        if (matches.Length != 1 || matches[0].sharedMesh == null)
                            throw new InvalidOperationException("Expected exactly one non-empty UCX mesh named " + colliderName);

                        Mesh colliderMesh = matches[0].sharedMesh;
                        long indexCount = 0;
                        for (int subMesh = 0; subMesh < colliderMesh.subMeshCount; subMesh++)
                            indexCount += colliderMesh.GetIndexCount(subMesh);
                        long triangleCount = indexCount / 3;
                        if (triangleCount <= 0 || triangleCount > 255)
                            throw new InvalidOperationException(
                                "Unity convex MeshCollider limit exceeded: " + colliderName + "=" + triangleCount + " triangles.");

                        Transform sourceTransform = matches[0].transform;
                        var transformPath = new Stack<Transform>();
                        for (Transform current = sourceTransform; current != colliderInstance.transform; current = current.parent)
                        {
                            if (current == null)
                                throw new InvalidOperationException("UCX transform escaped prep hierarchy: " + colliderName);
                            transformPath.Push(current);
                        }

                        GameObject proxyRoot = new GameObject(colliderName + "_TransformRoot");
                        proxyRoot.layer = colliderInstance.layer;
                        proxyRoot.transform.SetParent(root.transform, false);
                        CopyLocalTransform(colliderInstance.transform, proxyRoot.transform);

                        Transform colliderTransform = proxyRoot.transform;
                        while (transformPath.Count > 0)
                        {
                            Transform sourceNode = transformPath.Pop();
                            GameObject proxyNode = new GameObject(sourceNode.name);
                            proxyNode.layer = sourceNode.gameObject.layer;
                            proxyNode.transform.SetParent(colliderTransform, false);
                            CopyLocalTransform(sourceNode, proxyNode.transform);
                            colliderTransform = proxyNode.transform;
                        }

                        MeshCollider meshCollider = colliderTransform.gameObject.AddComponent<MeshCollider>();
                        meshCollider.sharedMesh = colliderMesh;
                        meshCollider.convex = true;
                        if (meshCollider.sharedMesh == null || !meshCollider.convex)
                            throw new InvalidOperationException("Unity rejected convex UCX collider: " + colliderName);
                    }
                }

                GameObject prefab = PrefabUtility.SaveAsPrefabAsset(root, prefabPath);
                if (prefab == null)
                    throw new InvalidOperationException("Unity failed to save LODGroup Prefab: " + prefabPath);

                SetGeneratedMarker(prefabPath, prepAssetPath, metadataPath);
                Debug.Log("[Games-dev Studio] Auto-created/updated LODGroup Prefab: " + prefabPath);
                return true;
            }
            catch (Exception exception)
            {
                Debug.LogError("[Games-dev Studio] LODGroup prefab build failed for " + prepAssetPath + ": " + exception);
                return false;
            }
            finally
            {
                if (colliderInstance != null)
                    UnityEngine.Object.DestroyImmediate(colliderInstance);
                UnityEngine.Object.DestroyImmediate(root);
            }
        }

        private static LODEntry[][] ValidateAndGroupMetadata(string prepAssetPath, LODMetadata metadata)
        {
            if (metadata == null || metadata.lods == null || metadata.lods.Length == 0)
                throw new InvalidOperationException("LOD metadata contains no entries.");
            if (metadata.lods.Any(entry => entry == null))
                throw new InvalidOperationException("LOD metadata contains a null entry.");

            LODEntry[][] levels = metadata.lods
                .GroupBy(entry => entry.level)
                .OrderBy(group => group.Key)
                .Select(group => group.ToArray())
                .ToArray();

            if (levels.Length < 2)
                throw new InvalidOperationException("LODGroup requires at least two levels.");
            if (!metadata.lods.Select(entry => entry.level).Distinct().OrderBy(level => level)
                .SequenceEqual(Enumerable.Range(0, levels.Length)))
                throw new InvalidOperationException("LOD levels must be contiguous and start at zero.");
            if (metadata.lods.Select(entry => entry.file).Distinct(StringComparer.OrdinalIgnoreCase).Count() != metadata.lods.Length)
                throw new InvalidOperationException("LOD metadata reuses a GLB file across multiple levels.");

            var expectedMeshes = new HashSet<string>(
                levels[0].Select(entry => entry.mesh_name),
                StringComparer.Ordinal);
            if (expectedMeshes.Count == 0 || expectedMeshes.Contains(string.Empty))
                throw new InvalidOperationException("LOD0 metadata contains an empty mesh name.");

            float previousThreshold = 1f;
            string folder = Path.GetDirectoryName(prepAssetPath);
            for (int index = 0; index < levels.Length; index++)
            {
                LODEntry[] entries = levels[index];
                if (entries.Select(entry => entry.mesh_name).Distinct(StringComparer.Ordinal).Count() != entries.Length)
                    throw new InvalidOperationException("LOD" + index + " contains duplicate mesh names.");
                if (entries.Select(entry => entry.file).Distinct(StringComparer.OrdinalIgnoreCase).Count() != entries.Length)
                    throw new InvalidOperationException("LOD" + index + " contains duplicate files.");
                if (entries.Any(entry => string.IsNullOrWhiteSpace(entry.mesh_name) ||
                                         string.IsNullOrWhiteSpace(entry.file) ||
                                         Path.GetFileName(entry.file) != entry.file ||
                                         entry.file.IndexOfAny(new[] { '/', '\\' }) >= 0 ||
                                         !Path.GetExtension(entry.file).Equals(".glb", StringComparison.OrdinalIgnoreCase)))
                    throw new InvalidOperationException("LOD" + index + " contains an unsafe or empty file/mesh name.");

                var currentMeshes = new HashSet<string>(entries.Select(entry => entry.mesh_name), StringComparer.Ordinal);
                if (!currentMeshes.SetEquals(expectedMeshes))
                    throw new InvalidOperationException("LOD" + index + " mesh set does not match LOD0.");

                float threshold = entries[0].screen_relative_size;
                if (entries.Any(entry => float.IsNaN(entry.screen_relative_size) ||
                                         float.IsInfinity(entry.screen_relative_size) ||
                                         !Mathf.Approximately(entry.screen_relative_size, threshold)))
                    throw new InvalidOperationException("Meshes disagree on LOD" + index + " transition size.");

                if (index == 0)
                {
                    if (!Mathf.Approximately(threshold, 1f))
                        throw new InvalidOperationException("LOD0 screen_relative_size must equal 1.0.");
                }
                else
                {
                    if (!(threshold > 0f && threshold < previousThreshold))
                        throw new InvalidOperationException("LOD" + index + " transition must be positive and decreasing.");
                }
                previousThreshold = threshold;

                foreach (LODEntry entry in entries)
                {
                    string modelPath = NormalizeAssetPath(Path.Combine(folder, entry.file));
                    if (AssetDatabase.LoadAssetAtPath<GameObject>(modelPath) == null)
                        throw new InvalidOperationException("Referenced LOD GLB is missing or not imported: " + modelPath);
                }
            }

            if (metadata.colliders != null &&
                (metadata.colliders.Any(name => string.IsNullOrWhiteSpace(name) || !name.StartsWith("UCX_", StringComparison.Ordinal)) ||
                 metadata.colliders.Distinct(StringComparer.Ordinal).Count() != metadata.colliders.Length))
                throw new InvalidOperationException("Collider metadata contains empty, non-UCX, or duplicate names.");

            return levels;
        }

        private static bool CanUpdateGeneratedPrefab(string prefabPath, string sourceAssetPath)
        {
            bool prefabExists = AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath) != null ||
                                File.Exists(ToAbsolutePath(prefabPath));
            if (!prefabExists)
                return true;

            AssetImporter importer = AssetImporter.GetAtPath(prefabPath);
            string expectedSource = "source=" + NormalizeAssetPath(sourceAssetPath) + ";";
            if (importer == null ||
                string.IsNullOrEmpty(importer.userData) ||
                !importer.userData.StartsWith(GeneratedMarker, StringComparison.Ordinal) ||
                importer.userData.IndexOf(expectedSource, StringComparison.OrdinalIgnoreCase) < 0)
            {
                Debug.LogWarning("[Games-dev Studio] Preserving existing unmarked/differently sourced Prefab; not overwriting: " + prefabPath);
                return false;
            }

            return true;
        }

        private static void SetGeneratedMarker(string prefabPath, string sourceAssetPath, string metadataPath)
        {
            AssetImporter importer = AssetImporter.GetAtPath(prefabPath);
            if (importer == null)
            {
                Debug.LogWarning("[Games-dev Studio] Prefab saved but Unity importer marker is unavailable: " + prefabPath);
                return;
            }

            importer.userData = GeneratedMarker +
                "source=" + NormalizeAssetPath(sourceAssetPath) + ";" +
                "metadata=" + NormalizeAssetPath(metadataPath);
            importer.SaveAndReimport();
        }

        private static LODMetadata ReadMetadata(string metadataPath)
        {
            try
            {
                TextAsset asset = AssetDatabase.LoadAssetAtPath<TextAsset>(metadataPath);
                string json = asset != null ? asset.text : File.ReadAllText(ToAbsolutePath(metadataPath));
                return JsonUtility.FromJson<LODMetadata>(json);
            }
            catch (Exception exception)
            {
                Debug.LogError("[Games-dev Studio] Could not read LOD metadata " + metadataPath + ": " + exception.Message);
                return null;
            }
        }

        private static string GetMetadataPathForPrep(string prepAssetPath)
        {
            string stem = Path.GetFileNameWithoutExtension(prepAssetPath);
            if (!stem.EndsWith("_prep", StringComparison.OrdinalIgnoreCase))
                return string.Empty;
            stem = stem.Substring(0, stem.Length - "_prep".Length);
            return NormalizeAssetPath(Path.Combine(Path.GetDirectoryName(prepAssetPath), stem + "_lod_metadata.json"));
        }

        private static string GetPrepPathFromMetadata(string metadataPath)
        {
            string stem = Path.GetFileNameWithoutExtension(metadataPath);
            const string suffix = "_lod_metadata";
            if (!stem.EndsWith(suffix, StringComparison.OrdinalIgnoreCase))
                return string.Empty;
            stem = stem.Substring(0, stem.Length - suffix.Length);
            return NormalizeAssetPath(Path.Combine(Path.GetDirectoryName(metadataPath), stem + "_prep.glb"));
        }

        private static bool IsMetadataFile(string path)
        {
            return Path.GetExtension(path).Equals(".json", StringComparison.OrdinalIgnoreCase) &&
                   Path.GetFileNameWithoutExtension(path).EndsWith("_lod_metadata", StringComparison.OrdinalIgnoreCase);
        }

        private static bool IsPrepFile(string path)
        {
            return Path.GetFileNameWithoutExtension(path).EndsWith("_prep", StringComparison.OrdinalIgnoreCase);
        }

        private static bool IsLODFile(string path)
        {
            string stem = Path.GetFileNameWithoutExtension(path);
            int marker = stem.LastIndexOf("_LOD", StringComparison.OrdinalIgnoreCase);
            return marker >= 0 &&
                   int.TryParse(stem.Substring(marker + 4), out int level) &&
                   level >= 0;
        }

        private static bool IsModelFile(string path)
        {
            string extension = Path.GetExtension(path).ToLowerInvariant();
            return extension == ".glb" || extension == ".gltf" || extension == ".fbx" || extension == ".obj";
        }

        private static string ToAbsolutePath(string assetPath)
        {
            string normalized = NormalizeAssetPath(assetPath);
            const string assetPrefix = "Assets/";
            if (normalized.StartsWith(assetPrefix, StringComparison.OrdinalIgnoreCase))
                return Path.GetFullPath(Path.Combine(Application.dataPath, normalized.Substring(assetPrefix.Length)));
            return Path.GetFullPath(normalized);
        }

        private static string NormalizeAssetPath(string path)
        {
            return (path ?? string.Empty).Replace('\\', '/');
        }

        private static void CopyLocalTransform(Transform source, Transform destination)
        {
            destination.localPosition = source.localPosition;
            destination.localRotation = source.localRotation;
            destination.localScale = source.localScale;
        }
    }
}
