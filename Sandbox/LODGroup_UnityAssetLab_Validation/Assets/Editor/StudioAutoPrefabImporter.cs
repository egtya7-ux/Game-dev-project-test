using System.IO;
using UnityEditor;
using UnityEngine;

namespace GamesDevStudio.Editor
{
    /// <summary>
    /// Automatically builds organized Prefabs in Assets/StudioPrefabs whenever
    /// assets are exported from Games-dev GALLERY.html into Assets/StudioImport.
    /// Compatible with glTFast (com.unity.cloud.gltfast) and Unity-MCP.
    /// </summary>
    public class StudioAutoPrefabImporter : AssetPostprocessor
    {
        private const string ImportRoot = "Assets/StudioImport/";
        private const string PrefabRoot = "Assets/StudioPrefabs";

        static void OnPostprocessAllAssets(
            string[] importedAssets,
            string[] deletedAssets,
            string[] movedAssets,
            string[] movedFromAssetPaths)
        {
            foreach (string assetPath in importedAssets)
            {
                if (!assetPath.StartsWith(ImportRoot))
                    continue;

                string ext = Path.GetExtension(assetPath).ToLowerInvariant();
                if (ext == ".glb" || ext == ".gltf" || ext == ".fbx" || ext == ".obj")
                {
                    CreatePrefabForModel(assetPath);
                }
            }
        }

        [MenuItem("Games-dev Studio/Rebuild Prefabs From StudioImport")]
        public static void RebuildAllStudioPrefabs()
        {
            if (!Directory.Exists(ImportRoot))
            {
                Debug.LogWarning("[Games-dev Studio] Assets/StudioImport does not exist yet.");
                return;
            }

            string[] guids = AssetDatabase.FindAssets("t:GameObject", new[] { "Assets/StudioImport" });
            int created = 0;
            foreach (string guid in guids)
            {
                string path = AssetDatabase.GUIDToAssetPath(guid);
                if (CreatePrefabForModel(path))
                    created++;
            }
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh();
            Debug.Log($"[Games-dev Studio] Built/updated {created} Prefabs in {PrefabRoot}.");
        }

        private static bool CreatePrefabForModel(string modelAssetPath)
        {
            GameObject modelObj = AssetDatabase.LoadAssetAtPath<GameObject>(modelAssetPath);
            if (modelObj == null)
                return false;

            if (!AssetDatabase.IsValidFolder(PrefabRoot))
                AssetDatabase.CreateFolder("Assets", "StudioPrefabs");

            string folderName = Path.GetFileName(Path.GetDirectoryName(modelAssetPath) ?? "Asset");
            string safeName = string.IsNullOrEmpty(folderName) ? Path.GetFileNameWithoutExtension(modelAssetPath) : folderName;
            string prefabPath = $"{PrefabRoot}/{safeName}.prefab";

            GameObject instance = (GameObject)PrefabUtility.InstantiatePrefab(modelObj);
            if (instance == null)
                return false;

            try
            {
                instance.name = safeName;
                PrefabUtility.SaveAsPrefabAsset(instance, prefabPath);
                Debug.Log($"[Games-dev Studio] Auto-created Prefab: {prefabPath}");
                return true;
            }
            finally
            {
                Object.DestroyImmediate(instance);
            }
        }
    }
}
