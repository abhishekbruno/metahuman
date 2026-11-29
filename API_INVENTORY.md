# Verified MetaHuman & Bridge API Inventory (`ARC 01`)

Every symbol, signature, and exposure status listed below was directly inspected in local UE 5.8.4 headers/Python modules (`D:\UE_5.8`), the audited bridge (`D:\work\unreal-codex-mcp-integration`), and `woofyroblex/MetaHuman-DNA-Calibration` (`8297ff1`). **No APIs are extrapolated or invented.**

---

## 1. Existing Unreal–Codex MCP Surface (`unreal-mcp`)

| Layer / Toolset | Verified Tools / Interfaces | Access Method | MetaHuman Applicability & Limits |
| :--- | :--- | :--- | :--- |
| **Meta-Tools** (`ModelContextProtocol`) | `list_toolsets`, `describe_toolset`, `call_tool` | Loopback HTTP JSON-RPC (`127.0.0.1:8000/mcp`) | Required discovery entrypoints (`bEnableToolSearch`) |
| **`AssetTools`** (`editor_toolset.toolsets.asset.AssetTools`) | `find_assets`, `exists`, `get_asset_class`, `get_asset_tags`, `get_metadata_tags`, `get_dependencies`, `get_referencers`, `is_dirty`, `save_assets`, `duplicate`, `move`, `delete`, `read_file`, `write_file` | Live `unreal-mcp` (`AllToolsets`) | Discovers `/Game/` assets; `read_file`/`write_file` restricted to `{.txt,.json,.csv,.html,.py,.md}` (<=80 KB), **cannot read `.dna`** |
| **`SkeletalMeshTools`** (`editor_toolset.toolsets.skeletal_mesh.SkeletalMeshTools`) | `get_lod_count`, `get_vertex_count`, `get_section_count`, `get_bounds`, `get_skeleton`, `get_bone_names`, `get_bone_parent`, `get_bone_children`, `get_material_slots`, `get_morph_target_names`, `get_physics_asset` | Live `unreal-mcp` (`AllToolsets`) | Inspects assembled/exported `USkeletalMesh` rigs (`head`/`body` bones & morphs) |
| **`ObjectTools`** (`editor_toolset.toolsets.object.ObjectTools`) | `get_class`, `list_properties`, `get_properties`, `set_properties`, `reset_properties`, `search_subclasses` | Live `unreal-mcp` (`AllToolsets`) | Inspects reflected `UPROPERTY` fields on `UMetaHumanCharacter` / `UDNAAsset`; **note `get_properties` fails if any key is invalid** (`API-01`) |
| **`SceneTools` / `ActorTools` / `LogsToolset` / `EditorAppToolset`** | `get_current_level`, `find_actors`, `get_actor_transform`, `get_components`, `GetLogEntries`, `IsPIERunning` | Live `unreal-mcp` (`AllToolsets`) | Identity verification & spawned MetaHuman actor inspection |
| **`ProgrammaticExecutionToolset`** (`programmatic.py`) | `execute_tool_script` | Live `unreal-mcp` (`AllToolsets`) | **CANNOT `import unreal`**: AST + `__import__` allowlist permits ONLY `json, math, datetime, copy, re, time` + `execute_tool()` |

---

## 2. UE 5.8 Experimental `MetaHumanGenerator` Toolset

**Source:** `D:\UE_5.8\Engine\Plugins\Experimental\Toolsets\MetaHumanGenerator\Content\Python\metahuman_toolset\metahuman.py` & `session.py`  
**Availability:** **DISABLED BY DEFAULT & BLOCKED ON HOST** (`EnabledByDefault: false`, NOT in `AllToolsets.uplugin`, requires `MetaHumanCharacter` plugin + `IsOptionalMetaHumanContentInstalled() == True`).

| Tool (`MetaHumanToolset`) | Signature | Operation | Underlying UE 5.8 API |
| :--- | :--- | :---: | :--- |
| `begin_edit` | `(object_path: str) -> MetaHumanEditSession` | State/Read | `MetaHumanCharacterEditorSubsystem.try_add_object_to_edit` |
| `end_edit` | `(session: MetaHumanEditSession) -> None` | State | `MetaHumanCharacterEditorSubsystem.remove_object_to_edit` |
| `create` | `(asset_path: str) -> unreal.MetaHumanCharacter` | Write | `AssetTools.create_asset(..., MetaHumanCharacterFactoryNew)` |
| `get_body_shape` | `(session) -> BodyShape` | Read | `get_body_constraints(scale_measurement_ranges_with_height=False)` |
| `set_body_shape` | `(session, body_shape: BodyShape) -> None` | Write | `set_body_constraints`, `commit_body_state`, `MetaHumanGeneratorSubsystemWrapper.reset_neck_to_body` |
| `get_skin_tone` | `(session) -> SkinTone` | Read | `character.skin_settings.skin.{u,v}` |
| `set_skin_tone` | `(session, skin_tone: SkinTone) -> None` | Write | `commit_skin_settings` |
| `get_eye_color` | `(session) -> EyeColor` | Read | `character.eyes_settings.eye_right.iris.primary_color_{u,v}` |
| `set_eye_color` | `(session, eye_color: EyeColor) -> None` | Write | `commit_eyes_settings` |

**Notable Gaps in `MetaHumanToolset`:** Does **not** expose `BuildMetaHuman`, `RequestAutoRigging`, `RequestTextureSources`, `ExportDNA`, `ExportDCC`, `ImportFromFaceDna`, `ImportBodyWholeRig`, `GetFaceLandmarks`, wardrobe/groom selection, or `UDNAAsset` inspection.

---

## 3. UE 5.8 `MetaHumanCharacter` Plugin APIs

**Plugin:** `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCharacter\` (`IsBetaVersion: true`, `EnabledByDefault: false`).  
**Python Exposure:** Available inside UE 5.8 Editor Python (`3.11.8`), verified via `Content/Python/examples/*.py` & `test_*.py`. Not directly exposed over `AllToolsets` MCP.

### 3.1 `UMetaHumanCharacterEditorSubsystem` (`MetaHumanCharacterEditorSubsystem.h`)

| Category | Verified `UFUNCTION(BlueprintCallable)` / Python Methods | C++-Only / Non-`UFUNCTION` Methods (Not in `unreal` Python) |
| :--- | :--- | :--- |
| **Edit Lifecycle** | `TryAddObjectToEdit`, `IsObjectAddedForEditing`, `RemoveObjectToEdit` | `InitializeMetaHumanCharacter`, `RemoveTexturesAndRigs`, `GetMetaHumanCharacterEditorData` |
| **Preview & Assembly** | `GetPreviewCollection`, `OnEditPreviewCollection`, `RunCharacterEditorPipelineForPreview` (`ScriptName="AssembleForPreview"`), `SpawnMetaHumanActor`, `CanBuildMetaHuman(const UMetaHumanCharacter*, bool)`, `BuildMetaHuman` | `TryGenerateCharacterAssets`, `TryGetCharacterPreviewAssets`, `CreateCombinedFaceAndBodyMesh`, `CreateMetaHumanCharacterEditorActor` |
| **Skin / Eyes / Makeup / Head** | `CommitHeadModelSettings`, `CommitSkinSettings`, `RequestTextureSources` (cloud/service), `CommitEyesSettings`, `CommitMakeupSettings`, `CompareFaceTextures` | `IsTextureSynthesisEnabled`, `ApplySkinSettings`, `ApplyEyesSettings`, `ApplyMakeupSettings`, `GetSkinTone`, `EstimateSkinTone` |
| **Face Sculpting & Rigging** | `CommitFaceState(UMetaHumanCharacter*)`, `CompareFaceState`, `GetFaceLandmarks`, `TranslateFaceLandmarks`, `GetFaceModelCoefficients`, `SetFaceModelCoefficients`, `RequestAutoRigging` (cloud/service), `RemoveFaceRig` | `GetFaceState`, `CopyFaceState`, `ApplyFaceState`, `CommitFaceState(..., FState)`, `GetFaceDnaToSkelMeshMap`, `AlignFaceDNAWithBody`, `ApplyFaceDNA`, `ImportFaceDNA`, `CommitFaceDNA`, `ResetCharacterFace`, `GetFaceGizmos`, `SetFaceGizmo*`, `BlendFaceRegion`, `GetRiggingState`, `RemoveBodyRig` |
| **DNA & Mesh Conforming** | `FitStateToTargetVertices`, `ImportFromIdentity`, `ImportFromFaceDna(UMetaHumanCharacter*, FString, FImportFromDNAParams)`, `ImportFromTemplate`, `GetMeshForBodyConformingFromTemplate`, `GetMeshForBodyConformingFromDNA`, `GetJointsForBodyConformingFromTemplate`, `GetJointsForBodyConformingFromDNA`, `FitFaceStateFromBodyWithEyesTeethTemplate`, `FitFaceStateFromBodyWithEyesTeethDNA`, `GetMeshDataForConforming`, `ConformToTargetMeshes`, `TrackFaceLandmarksFromImage`, `CommitPosedStateAsAPose`, `AlignToTargetMeshes`, `CommitTargetMeshKeypoints`, `GetPresetBodyKeyPoints`, `ConformBodyToTarget`, `SetBodyJoints`, `SetBodyMesh`, `ImportBodyWholeRig(UMetaHumanCharacter*, FString, FString)` | `FitToFaceDna`, `ApplyBodyDNA`, `CommitBodyDNA`, `ParametricFitToDnaBody`, `ParametricFitToCompatibilityBody`, `ConformBody`, `GetBodyState`, `CopyBodyState`, `ApplyBodyState`, `CommitBodyState(..., FState)` |
| **Body Constraints** | `GetBodyConstraints`, `SetBodyConstraints`, `CommitBodyState(UMetaHumanCharacter*)`, `CompareBodyState` | `ResetParametricBody`, `SetMetaHumanBodyType`, `IsFixedBodyType`, `GetBodyGizmos`, `BlendBodyRegion` |

### 3.2 `UMetaHumanCharacterExportBlueprintLibrary` (`MetaHumanCharacterExportBlueprintLibrary.h`)
All 5 static methods are `UFUNCTION(BlueprintCallable)` and verified in `example_export_tools.py`:
- `ExportDCC(InCharacter, FMetaHumanDCCExportParams)` (`export_dcc`)
- `ExportDNA(InCharacter, FMetaHumanDNAExportParams)` (`export_dna` — writes `UDNA` assets to `ProjectPath` and/or `.dna` files to `ExternalPath`)
- `ExportGeometry(InCharacter, FMetaHumanGeometryExportParams)` (`export_geometry`)
- `ExportMaterials(InCharacter, FMetaHumanMaterialsExportParams)` (`export_materials`)
- `ExportPosedDNA(InCharacter, FMetaHumanPosedDNAExportParams)` (`export_posed_dna`)

### 3.3 `UMetaHumanCharacter`, `UMetaHumanCollection` & `UMetaHumanInstance`
- `UMetaHumanCharacter` (`MetaHumanCharacter.h`): `UCLASS(BlueprintType)` exposing `BlueprintReadOnly`/`ReadWrite` properties (`FaceEvaluationSettings`, `HeadModelSettings`, `SkinSettings`, `EyesSettings`, `MakeupSettings`, `ViewportSettings`, `bHasHighResolutionTextures`, `bFixedBodyType`, `InternalCollection`). Raw DNA buffers (`GetFaceDNABuffer`, `GetBodyDNABuffer`, `HasFaceDNA`, `HasBodyDNA`) are **C++-only**.
- `UMetaHumanCharacterPalette::TryAddItemFromWardrobeItem` (`UFUNCTION(BlueprintCallable)`).
- `UMetaHumanInstance` (`MetaHumanInstance.h`): `Assemble`, `GetAssemblyOutput`, `IsAssembled`, `SetMetaHumanCollection`, `SetSingleSlotSelection`, `TryAddSlotSelection`, `GetSlotSelectionData`.
- `UMetaHumanCollectionBlueprintLibrary`: `GetSlotNames`, `GetAllItemKeys`, `GetItemKeysForSlot`, `GetItemDisplayName`, `GetInstanceParametersForItem`, `TryGetInstanceParameter`, `GetBool/Float/Name/String/Color/Object/SoftObject` setters/getters.
- `UMetaHumanRigLogicUnpackLibrary`: **C++-only** (no `UCLASS`/`UFUNCTION`).

---

## 4. UE 5.8 `MetaHumanSDK`, `RigLogic`, `DNACalib` & `MetaHumanAnimator`

| Module / Class | Verified `UFUNCTION` / Python-Accessible APIs | C++-Only APIs & Constraints |
| :--- | :--- | :--- |
| **`UMetaHumanAssetManager`** (`MetaHumanAssetManager.h`) | `FindAssetsForPackaging(EMetaHumanAssetType)`, `IsAssetOfType`, `CreateArchive`, `UpdateAssetDependencies`, `UpdateAssetDetails` | `ImportArchive`, `IsMetaHumanBodyCompatibleSkeleton`, `IsMetaHumanFaceCompatibleSkeleton`, `FindExcludableSubAssets` |
| **`UMetaHumanAssetReport` & `UMetaHumanVerificationRuleCollection`** | `GenerateJsonReport`, `GenerateHtmlReport`, `GetReportResult`, `ApplyAllRules` | `UVerifyMetaHumanCharacter` doc comment notes: *"Currently only handles 'Legacy' MetaHuman Characters"* |
| **`FMetaHumanImport` & `UMetaHumanInterchangeDnaTranslator`** | None (`UMetaHumanInterchangeDnaTranslator` implements Interchange `Translate`/`GetSupportedFormats` for `.dna`) | C++ Interchange pipeline (`InterchangeDNA`) |
| **`RigLogicEditor.UDNAImporterLibrary`** (`DNAImporterLibrary.h`) | `ImportAndAttachDNA(FileName, USkeletalMesh*, bReplaceExisting)` (`ImportSkeletalMeshDNA` deprecated in 5.8) | Requires `USkeletalMesh*`; no read-only DNA inspection `UFUNCTION` |
| **`RigLogicModule.UDNAAsset`** (`DNAAsset.h`) | `UCLASS(BlueprintType)` (`DisplayName="Legacy MetaHuman DNA Data"`), `MetaData` (`TMap<FString,FString>`). Also `UEvaluateRig` (`SetRigDNAFromAsset(UDNA*)`, `EvaluateRawControls`) | `GetDNAReader()` returns `TSharedPtr<IDNAReader>` (**C++-only**) |
| **`DNACalibModule`** (`DNACalibCommand.h`, `DNACalibDNAReader.h`) | None (`0` `UFUNCTION`s in `DNACalib`) | Pure C++ `FDNACalibDNAReader` + `IDNACalibCommand` wrappers (`DNACalibLib` `6.16.3`) |
| **`MetaHumanAnimator`** (`MetaHumanIdentity`, `MetaHumanPerformance`, `MetaHumanCalibrationGenerator`, `MetaHumanCaptureSourceSync`) | `ImportDNAFile`, `ExportDNADataToFiles`, `Conform`, `StartPipeline`, `ExportAnimationSequence`, `ExportLevelSequence`, `BatchGenerateCameraCalibration` | Requires capture/footage assets; `CreateDNAForIdentity` / `LogInToAutoRigService` require Epic cloud authentication |

---

## 5. Legacy `MetaHuman-DNA-Calibration` APIs (UE <= 5.5 / `FileVersion 2.1` Only)

**Source:** `https://github.com/woofyroblex/MetaHuman-DNA-Calibration.git` (v1.3.1, `8297ff1`)  
**Hard Compatibility Boundary:** `dna::DNA::load` strictly enforces `Version{2, 1}` (`DNA_VERSION_STRING "7.1.0"`). Rejects UE 5.6+ / 5.8 `.dna` files (`FileVersion 2.2–2.8`).

| Package / Layer | Verified Symbols & APIs | Runtime Requirements |
| :--- | :--- | :--- |
| **`dna` (`PyDNA`, SWIG)** | `FileStream`, `MemoryMappedFileStream`, `MemoryStream`, `BinaryStreamReader`, `BinaryStreamWriter`, `JSONStreamReader` (README notes reading JSON currently fails), `JSONStreamWriter`, `DataLayer_{Descriptor,Definition,Behavior,Geometry,GeometryWithoutBlendShapes,AllWithoutBlendShapes,All}`, `Status.isOk()` / `Status.get()` | Compiled `.pyd` for Python `3.7` / `3.9` / `3.10` + `dnacalib.dll` |
| **`dnacalib` (`PyDNACalib`, SWIG, `DNAC 6.8.0`)** | `DNACalibDNAReader`, `CommandSequence`, `VectorOperation_{Add,Interpolate,...}`, and 21 commands: `CalculateMeshLowerLODsCommand`, `ClearBlendShapesCommand`, `ConditionalCommand` (C++), `PruneBlendShapeTargetsCommand`, `RemoveAnimatedMapCommand`, `RemoveBlendShapeCommand`, `RemoveJointAnimationCommand`, `RemoveJointCommand`, `RemoveMeshCommand`, `RenameAnimatedMapCommand`, `RenameBlendShapeCommand`, `RenameJointCommand`, `RenameMeshCommand`, `RotateCommand`, `ScaleCommand`, `SetBlendShapeTargetDeltasCommand`, `SetLODsCommand`, `SetNeutralJointRotationsCommand`, `SetNeutralJointTranslationsCommand`, `SetSkinWeightsCommand`, `SetVertexPositionsCommand`, `TranslateCommand` | Same Python `3.7` / `3.9` / `3.10` `.pyd` ABI |
| **`dna_viewer`** | `DNA` (`dnalib.py`, wraps `BinaryStreamReader`), `Config`, `RigConfig`, `build_meshes`, `build_rig` | `build_meshes`/`build_rig` strictly require Autodesk **Maya** (`maya.cmds`, `maya.mel`, `maya.api.OpenMaya`) |

---

## 6. Gap Summary for ARC 02 / ARC 03

1. **No Existing Read-Only DNA Inspection Over `unreal-mcp`:** Neither `AllToolsets` nor `MetaHumanGenerator` exposes `.dna` header/layer/joint/mesh inspection. `NativeDnaInspector` (ARC 02) fills this gap cleanly in host Python without Epic binaries.
2. **No `UMetaHumanCharacter` / `UMetaHumanAssetManager` Discovery Over `unreal-mcp`:** `MetaHumanGenerator` omits assembly, export, DNA conforming, and verification APIs, and refuses to register when Optional Content is missing. ARC 03 should evaluate a minimal, read-only/bounded `MetaHumanBridgeToolset` plugin in UE 5.8 wrapping `UMetaHumanAssetManager`, `UDNAAsset`, and non-synthesizing `UMetaHumanCharacter` metadata.
3. **Cloud-Dependent Operations:** `RequestAutoRigging`, `RequestTextureSources`, and `MetaHumanIdentity.CreateDNAForIdentity` invoke Epic cloud services requiring Epic/EOS authentication inside Unreal Editor; they cannot run offline or via local Codex auth.
