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
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;

namespace GamesDevStudio.Editor
{
    public static class StudioLODGroupPrototype
    {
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
            public string file = string.Empty;
            public float screen_relative_size;
            public string mesh_name = string.Empty;
        }

        private const string FixtureFolder = "Assets/StudioImport/FixtureCar";
        private const string MetadataAssetPath = FixtureFolder + "/fixture_car_lod_metadata.json";
        private const string PrepAssetPath = FixtureFolder + "/fixture_car_prep.glb";
        private const string OutputPath = "Assets/StudioPrefabs/FixtureCar_LODGroup.prefab";

        public static string BuildFixturePrefab()
        {
            var metadataAsset = AssetDatabase.LoadAssetAtPath<TextAsset>(MetadataAssetPath);
            if (metadataAsset == null)
                throw new InvalidOperationException("LOD metadata was not imported: " + MetadataAssetPath);

            var metadata = JsonUtility.FromJson<Metadata>(metadataAsset.text);
            ValidateMetadata(metadata);

            var levels = metadata.lods.GroupBy(entry => entry.level).OrderBy(group => group.Key).ToArray();
            var levelEntries = levels.Select(group => group.ToArray()).ToArray();

            if (!AssetDatabase.IsValidFolder("Assets/StudioPrefabs"))
                AssetDatabase.CreateFolder("Assets", "StudioPrefabs");

            var root = new GameObject("FixtureCar");
            try
            {
                var renderersByLevel = new List<Renderer[]>();
                for (int index = 0; index < levels.Length; index++)
                {
                    int levelNumber = levels[index].Key;
                    var levelRoot = new GameObject("LOD" + levelNumber);
                    levelRoot.transform.SetParent(root.transform, false);
                    var levelRenderers = new List<Renderer>();

                    foreach (var entry in levelEntries[index])
                    {
                        string modelPath = FixtureFolder + "/" + entry.file;
                        var model = AssetDatabase.LoadAssetAtPath<GameObject>(modelPath);
                        if (model == null)
                            throw new InvalidOperationException("LOD model was not imported: " + modelPath);

                        var instance = PrefabUtility.InstantiatePrefab(model) as GameObject;
                        if (instance == null)
                            throw new InvalidOperationException("Could not instantiate LOD model: " + modelPath);

                        instance.name = entry.mesh_name + "_LOD" + levelNumber;
                        instance.transform.SetParent(levelRoot.transform, false);

                        var renderers = instance.GetComponentsInChildren<Renderer>(true);
                        if (renderers.Length == 0)
                            throw new InvalidOperationException("LOD model has no renderers: " + modelPath);
                        levelRenderers.AddRange(renderers);
                    }

                    renderersByLevel.Add(levelRenderers.ToArray());
                }

                var lods = new LOD[levels.Length];
                for (int index = 0; index < levels.Length; index++)
                {
                    float transitionHeight = index + 1 < levels.Length
                        ? levelEntries[index + 1][0].screen_relative_size
                        : 0f;
                    lods[index] = new LOD(transitionHeight, renderersByLevel[index]);
                }

                var lodGroup = root.AddComponent<LODGroup>();
                lodGroup.SetLODs(lods);
                lodGroup.RecalculateBounds();

                var colliderSource = AssetDatabase.LoadAssetAtPath<GameObject>(PrepAssetPath);
                if (colliderSource == null)
                    throw new InvalidOperationException("Combined prep model was not imported: " + PrepAssetPath);

                var colliderInstance = PrefabUtility.InstantiatePrefab(colliderSource) as GameObject;
                if (colliderInstance == null)
                    throw new InvalidOperationException("Could not instantiate combined prep model.");

                try
                {
                    var sourceFilters = colliderInstance.GetComponentsInChildren<MeshFilter>(true)
                        .Where(filter => filter.gameObject.name.StartsWith("UCX_", StringComparison.Ordinal))
                        .GroupBy(filter => filter.gameObject.name, StringComparer.Ordinal)
                        .ToDictionary(group => group.Key, group => group.ToArray(), StringComparer.Ordinal);

                    foreach (string colliderName in metadata.colliders)
                    {
                        if (!sourceFilters.TryGetValue(colliderName, out var matches) || matches.Length != 1)
                            throw new InvalidOperationException(
                                "Expected exactly one UCX mesh named " + colliderName +
                                " in prep GLB; found " + (matches == null ? 0 : matches.Length));

                        var sourceFilter = matches[0];
                        if (sourceFilter.sharedMesh == null)
                            throw new InvalidOperationException("UCX collider mesh is empty: " + colliderName);

                        var proxyRoot = new GameObject(colliderName + "_TransformRoot");
                        proxyRoot.transform.SetParent(root.transform, false);
                        CopyLocalTransform(colliderInstance.transform, proxyRoot.transform);

                        var transformPath = new Stack<Transform>();
                        for (Transform current = sourceFilter.transform;
                             current != colliderInstance.transform;
                             current = current.parent)
                        {
                            if (current == null)
                                throw new InvalidOperationException(
                                    "UCX transform escaped the prep model hierarchy: " + colliderName);
                            transformPath.Push(current);
                        }

                        Transform colliderTransform = proxyRoot.transform;
                        while (transformPath.Count > 0)
                        {
                            Transform sourceTransform = transformPath.Pop();
                            var proxyObject = new GameObject(sourceTransform.name);
                            proxyObject.layer = sourceTransform.gameObject.layer;
                            proxyObject.transform.SetParent(colliderTransform, false);
                            CopyLocalTransform(sourceTransform, proxyObject.transform);
                            colliderTransform = proxyObject.transform;
                        }

                        var meshCollider = colliderTransform.gameObject.AddComponent<MeshCollider>();
                        meshCollider.sharedMesh = sourceFilter.sharedMesh;
                        meshCollider.convex = true;
                        if (meshCollider.sharedMesh == null || !meshCollider.convex)
                            throw new InvalidOperationException("Unity did not accept convex UCX mesh: " + colliderName);
                    }
                }
                finally
                {
                    UnityEngine.Object.DestroyImmediate(colliderInstance);
                }

                var prefab = PrefabUtility.SaveAsPrefabAsset(root, OutputPath);
                if (prefab == null)
                    throw new InvalidOperationException("Unity did not save the generated LODGroup prefab.");

                AssetDatabase.SaveAssets();
                AssetDatabase.Refresh();
                return OutputPath;
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(root);
            }
        }

        private static void ValidateMetadata(Metadata metadata)
        {
            if (metadata == null || metadata.lods == null || metadata.lods.Length == 0)
                throw new InvalidOperationException("LOD metadata contains no LOD entries.");
            if (metadata.lods.Any(entry => entry == null))
                throw new InvalidOperationException("LOD metadata contains a null LOD entry.");
            if (metadata.colliders == null || metadata.colliders.Length == 0)
                throw new InvalidOperationException("LOD metadata contains no UCX collider names.");
            if (metadata.colliders.Any(string.IsNullOrWhiteSpace) ||
                metadata.colliders.Distinct(StringComparer.Ordinal).Count() != metadata.colliders.Length)
                throw new InvalidOperationException("LOD metadata contains empty or duplicate collider names.");

            var levels = metadata.lods.GroupBy(entry => entry.level).OrderBy(group => group.Key).ToArray();
            if (levels.Length < 2)
                throw new InvalidOperationException("Fixture requires at least two distinct LOD levels.");
            if (!levels.Select(group => group.Key).SequenceEqual(Enumerable.Range(0, levels.Length)))
                throw new InvalidOperationException("LOD levels must be contiguous and start at level 0.");

            var expectedMeshes = new HashSet<string>(
                metadata.lods.Where(entry => entry.level == 0).Select(entry => entry.mesh_name),
                StringComparer.Ordinal);
            if (expectedMeshes.Count == 0 || expectedMeshes.Contains(string.Empty))
                throw new InvalidOperationException("LOD0 metadata contains an empty mesh name.");

            string fixtureRoot = Path.GetFullPath(Path.Combine(Application.dataPath, "StudioImport", "FixtureCar"))
                .TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;

            float previousThreshold = 1f;
            for (int index = 0; index < levels.Length; index++)
            {
                var entries = levels[index].ToArray();
                if (entries.Any(entry => entry == null))
                    throw new InvalidOperationException("LOD" + index + " contains a null metadata entry.");

                if (entries.Select(entry => entry.mesh_name).Distinct(StringComparer.Ordinal).Count() != entries.Length)
                    throw new InvalidOperationException("LOD" + index + " contains duplicate mesh_name entries.");
                if (entries.Select(entry => entry.file).Distinct(StringComparer.OrdinalIgnoreCase).Count() != entries.Length)
                    throw new InvalidOperationException("LOD" + index + " contains duplicate file entries.");
                if (entries.Any(entry => string.IsNullOrWhiteSpace(entry.mesh_name) ||
                                         string.IsNullOrWhiteSpace(entry.file)))
                    throw new InvalidOperationException("LOD" + index + " contains an empty mesh name or file.");

                var currentMeshes = new HashSet<string>(entries.Select(entry => entry.mesh_name), StringComparer.Ordinal);
                if (!currentMeshes.SetEquals(expectedMeshes))
                    throw new InvalidOperationException("LOD" + index + " mesh set does not match LOD0.");

                float threshold = entries[0].screen_relative_size;
                if (entries.Any(entry => !IsFinite(entry.screen_relative_size) ||
                                         !Mathf.Approximately(entry.screen_relative_size, threshold)))
                    throw new InvalidOperationException("Meshes disagree on LOD" + index + " transition size.");

                if (index == 0)
                {
                    if (!Mathf.Approximately(threshold, 1f))
                        throw new InvalidOperationException("LOD0 screen_relative_size must be 1.0.");
                }
                else
                {
                    if (!(threshold > 0f && threshold < previousThreshold))
                        throw new InvalidOperationException(
                            "LOD" + index + " transition must be positive and strictly lower than LOD" + (index - 1) + ".");
                }
                previousThreshold = threshold;

                foreach (var entry in entries)
                {
                    string fullPath = Path.GetFullPath(Path.Combine(fixtureRoot, entry.file));
                    if (!fullPath.StartsWith(fixtureRoot, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidOperationException("LOD file path escapes fixture folder: " + entry.file);
                    if (!File.Exists(fullPath))
                        throw new FileNotFoundException("LOD GLB file is missing: " + entry.file, fullPath);
                }
            }
        }

        private static bool IsFinite(float value)
        {
            return !float.IsNaN(value) && !float.IsInfinity(value);
        }

        private static void CopyLocalTransform(Transform source, Transform destination)
        {
            destination.localPosition = source.localPosition;
            destination.localRotation = source.localRotation;
            destination.localScale = source.localScale;
        }
    }
}
