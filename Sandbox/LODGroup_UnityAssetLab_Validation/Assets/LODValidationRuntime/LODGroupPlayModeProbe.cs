using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEngine;

public sealed class LODGroupPlayModeProbe : MonoBehaviour
{
    public LODGroup target;
    public Camera probeCamera;
    public string reportPath;
    public string previewDirectory;

    [Serializable]
    private sealed class RuntimeReport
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

    private void Start()
    {
        var report = new RuntimeReport();
        var evidence = new List<string>();
        var previewPaths = new List<string>();
        var nonBackgroundPixels = new List<string>();
        var errors = new List<string>();
        RenderTexture renderTexture = null;
        Texture2D image = null;
        Material previewMaterial = null;
        GameObject lightObject = null;
        var previousActive = RenderTexture.active;
        var background = new Color32(18, 22, 30, 255);

        try
        {
            if (target == null || probeCamera == null)
                throw new InvalidOperationException("Runtime LOD probe is missing its target or camera.");

            var lods = target.GetLODs();
            if (lods.Length != 3)
                throw new InvalidOperationException("Runtime probe expected exactly three LOD levels.");

            Shader shader = Shader.Find("Universal Render Pipeline/Lit") ??
                Shader.Find("Standard") ?? Shader.Find("Diffuse");
            if (shader == null)
                throw new InvalidOperationException("No preview shader is available.");

            previewMaterial = new Material(shader);
            if (previewMaterial.HasProperty("_BaseColor"))
                previewMaterial.SetColor("_BaseColor", new Color(0.68f, 0.72f, 0.78f, 1f));
            if (previewMaterial.HasProperty("_Color"))
                previewMaterial.SetColor("_Color", new Color(0.68f, 0.72f, 0.78f, 1f));

            foreach (var renderer in target.GetComponentsInChildren<Renderer>(true))
            {
                var materials = renderer.sharedMaterials;
                if (materials == null || materials.Length == 0)
                    materials = new[] { previewMaterial };
                else
                    for (int index = 0; index < materials.Length; index++)
                        materials[index] = previewMaterial;
                renderer.sharedMaterials = materials;
            }

            lightObject = new GameObject("LODPlayModeProbeLight");
            var light = lightObject.AddComponent<Light>();
            light.type = LightType.Directional;
            light.intensity = 1.25f;
            lightObject.transform.rotation = Quaternion.Euler(38f, -28f, 0f);

            probeCamera.enabled = false;
            probeCamera.clearFlags = CameraClearFlags.SolidColor;
            probeCamera.backgroundColor = background;
            probeCamera.fieldOfView = 42f;
            probeCamera.aspect = 1f;
            probeCamera.nearClipPlane = 0.01f;
            probeCamera.farClipPlane = 1000f;
            probeCamera.useOcclusionCulling = false;
            probeCamera.cullingMask = ~0;

            renderTexture = new RenderTexture(512, 512, 24, RenderTextureFormat.ARGB32);
            renderTexture.Create();
            probeCamera.targetTexture = renderTexture;
            image = new Texture2D(512, 512, TextureFormat.RGB24, false);

            string[] targetHeights = { "0.75", "0.375", "0.125" };
            float[] heights = { 0.75f, 0.375f, 0.125f };
            float lodBias = Mathf.Max(0.01f, QualitySettings.lodBias);
            report.lodBias = lodBias;
            report.qualityLevel = QualitySettings.GetQualityLevel();
            report.qualityName = QualitySettings.names[report.qualityLevel];
            Vector3 referencePoint = target.transform.TransformPoint(target.localReferencePoint);
            Vector3 direction = new Vector3(3f, 2f, 4f).normalized;
            float fovRadians = probeCamera.fieldOfView * Mathf.Deg2Rad;
            Directory.CreateDirectory(previewDirectory);

            bool allPassed = true;
            for (int expectedLod = 0; expectedLod < heights.Length; expectedLod++)
            {
                // Unity scales effective screen-relative height by QualitySettings.lodBias.
                float distance = target.size * lodBias /
                    (2f * Mathf.Tan(fovRadians * 0.5f) * heights[expectedLod]);
                probeCamera.transform.position = referencePoint + direction * distance;
                probeCamera.transform.LookAt(referencePoint);
                Physics.SyncTransforms();

                // First render uses the real automatic screen-relative LOD selection.
                target.ForceLOD(-1);
                probeCamera.Render();
                Color32[] automaticPixels = CapturePixels(renderTexture, image);
                string autoPath = Path.Combine(previewDirectory, "runtime_auto_lod" + expectedLod + ".png");
                File.WriteAllBytes(autoPath, image.EncodeToPNG());

                // Render the expected level at the exact same camera pose as a visual reference.
                target.ForceLOD(expectedLod);
                probeCamera.Render();
                Color32[] forcedPixels = CapturePixels(renderTexture, image);
                string forcedPath = Path.Combine(previewDirectory, "runtime_forced_lod" + expectedLod + ".png");
                File.WriteAllBytes(forcedPath, image.EncodeToPNG());

                int pixelDiff = CountDifferentPixels(automaticPixels, forcedPixels, 18);
                int foreground = CountNonBackgroundPixels(automaticPixels, background);
                int allowedDiff = Math.Max(50, automaticPixels.Length / 1000);
                bool pass = pixelDiff <= allowedDiff && foreground >= 50;
                allPassed &= pass;

                evidence.Add(
                    "screenHeight=" + targetHeights[expectedLod] +
                    " expectedLOD=" + expectedLod +
                    " autoVsForcedPixelDiff=" + pixelDiff +
                    " allowed=" + allowedDiff +
                    " foreground=" + foreground +
                    " " + (pass ? "PASS" : "FAIL"));
                previewPaths.Add(autoPath);
                previewPaths.Add(forcedPath);
                nonBackgroundPixels.Add(foreground.ToString());
                if (!pass)
                    errors.Add("Automatic LOD selection mismatch at screen height " + targetHeights[expectedLod]);
            }

            target.ForceLOD(-1);
            report.automaticLodSelectionVerified = allPassed;
            report.visualLodSwitchingVerified = allPassed;
            report.ok = allPassed;
        }
        catch (Exception exception)
        {
            errors.Add(exception.GetType().Name + ": " + exception.Message);
            report.ok = false;
            report.automaticLodSelectionVerified = false;
            report.visualLodSwitchingVerified = false;
        }
        finally
        {
            target?.ForceLOD(-1);
            probeCamera.targetTexture = null;
            RenderTexture.active = previousActive;
            if (image != null)
                DestroyImmediate(image);
            if (renderTexture != null)
            {
                renderTexture.Release();
                DestroyImmediate(renderTexture);
            }
            if (previewMaterial != null)
                DestroyImmediate(previewMaterial);
            if (lightObject != null)
                DestroyImmediate(lightObject);
        }

        report.evidence = string.Join(" | ", evidence);
        report.previewPaths = string.Join(",", previewPaths.Select(path => path.Replace('\\', '/')));
        report.nonBackgroundPixels = string.Join(",", nonBackgroundPixels);
        report.errors = string.Join(" | ", errors);
        Directory.CreateDirectory(Path.GetDirectoryName(reportPath));
        File.WriteAllText(reportPath, JsonUtility.ToJson(report, true));
        Debug.Log("LOD_PLAYMODE_SELECTION_VERIFICATION " + JsonUtility.ToJson(report, true));
    }

    private static Color32[] CapturePixels(RenderTexture renderTexture, Texture2D image)
    {
        RenderTexture.active = renderTexture;
        image.ReadPixels(new Rect(0, 0, renderTexture.width, renderTexture.height), 0, 0);
        image.Apply(false, false);
        return image.GetPixels32();
    }

    private static int CountDifferentPixels(Color32[] a, Color32[] b, int threshold)
    {
        int count = 0;
        int length = Math.Min(a.Length, b.Length);
        for (int index = 0; index < length; index++)
        {
            int delta = Mathf.Abs(a[index].r - b[index].r) +
                Mathf.Abs(a[index].g - b[index].g) +
                Mathf.Abs(a[index].b - b[index].b);
            if (delta > threshold)
                count++;
        }
        return count + Math.Abs(a.Length - b.Length);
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
}
