-- Builds the reader test fixture fixture.rbxm (shipped in scripts/pack-inspect/tests/fixtures/)
-- with lune 0.11.1 (offline, no Studio).
-- Usage:
--   sandbox-exec -p '(version 1)(allow default)(deny network*)' lune run scripts/pack-inspect/tests/make_fixture.luau <out_dir>
-- Then make the zstd copy with scripts/pack-inspect/tests/make_zstd_fixture.py and the
-- second-reader dump with scripts/pack-inspect/lune_vfx_dump.luau
-- (see scripts/pack-inspect/tests/README.md). Every value set here is asserted in
-- scripts/pack-inspect/tests/test_rbxm_vfx_manifest.py: change both together.
-- The asset ids are made up (1001 to 1005). The Script text below is never run: it holds lines the security grep
-- in references/packs.md must flag, so the test can prove the grep
-- still catches them.
local fs = require("@lune/fs")
local process = require("@lune/process")
local roblox = require("@lune/roblox")
local Instance, Enum = roblox.Instance, roblox.Enum
local CFrame, Vector3, Vector2, Color3 = roblox.CFrame, roblox.Vector3, roblox.Vector2, roblox.Color3
local NumberSequence, NumberSequenceKeypoint = roblox.NumberSequence, roblox.NumberSequenceKeypoint
local ColorSequence, ColorSequenceKeypoint = roblox.ColorSequence, roblox.ColorSequenceKeypoint
local NumberRange = roblox.NumberRange

local out = process.args[1]
if not out then
	print("usage: lune run scripts/pack-inspect/tests/make_fixture.luau <out_dir>")
	process.exit(2)
end

local fx = Instance.new("Model")
fx.Name = "fx"

-- Part with a full rotation (stored as rotation id 0 plus 9 floats).
local arc = Instance.new("Part")
arc.Name = "arc"
arc.Parent = fx
arc.CFrame = CFrame.new(1, 2, 3) * CFrame.fromOrientation(math.rad(10), math.rad(20), math.rad(30))
arc.Material = Enum.Material.Neon
arc.Shape = Enum.PartType.Ball
arc.Transparency = 0.25

-- Two Attachments with the SAME name, like the pack's arcs: one axis-aligned (one-byte rotation id), one full matrix.
local a0 = Instance.new("Attachment")
a0.Name = "Attachment"
a0.Parent = arc
a0.CFrame = CFrame.new(12, 0, 0) * CFrame.fromOrientation(0, math.rad(-90), 0)
local a1 = Instance.new("Attachment")
a1.Name = "Attachment"
a1.Parent = arc
a1.CFrame = CFrame.new(-12, 0.5, 0) * CFrame.fromOrientation(math.rad(-35), math.rad(120), math.rad(15))

-- All 24 axis-aligned rotations, one Attachment each (r01 .. r24, x position = index).
local holder = Instance.new("Part")
holder.Name = "rots"
holder.Parent = fx
local DIRS = { Vector3.new(1, 0, 0), Vector3.new(0, 1, 0), Vector3.new(0, 0, 1), Vector3.new(-1, 0, 0),
	Vector3.new(0, -1, 0), Vector3.new(0, 0, -1) }
local n = 0
for a = 1, 6 do
	for b = 1, 6 do
		if (a - 1) % 3 ~= (b - 1) % 3 then
			n += 1
			local at = Instance.new("Attachment")
			at.Name = string.format("r%02d", n)
			at.Parent = holder
			at.CFrame = CFrame.fromMatrix(Vector3.new(n, 0, 0), DIRS[a], DIRS[b], DIRS[a]:Cross(DIRS[b]))
		end
	end
end

-- Arc beam between the two same-named Attachments, plus one with Attachment1 left nil.
local beam = Instance.new("Beam")
beam.Name = "slash"
beam.Parent = a0
beam.Attachment0 = a0
beam.Attachment1 = a1
beam.Texture = "rbxassetid://1001"
beam.TextureMode = Enum.TextureMode.Wrap
beam.CurveSize0 = -14.87
beam.CurveSize1 = -14.87
beam.Segments = 40
beam.Width0 = 0.8
beam.Width1 = 25
beam.FaceCamera = true
beam.LightEmission = 1
beam.Brightness = 5
beam.ZOffset = -0.1
beam.Transparency = NumberSequence.new({ NumberSequenceKeypoint.new(0, 1), NumberSequenceKeypoint.new(0.19, 0),
	NumberSequenceKeypoint.new(0.78, 0), NumberSequenceKeypoint.new(1, 1) })
beam.Color = ColorSequence.new({ ColorSequenceKeypoint.new(0, Color3.fromRGB(123, 112, 248)),
	ColorSequenceKeypoint.new(1, Color3.fromRGB(253, 223, 158)) })
beam:SetAttribute("Width0", 0.8)
beam:SetAttribute("Width1", 25)
local loose = Instance.new("Beam")
loose.Name = "loose"
loose.Parent = arc
loose.Attachment0 = a0

-- Trail between the same pair.
local trail = Instance.new("Trail")
trail.Name = "trail"
trail.Parent = arc
trail.Attachment0 = a0
trail.Attachment1 = a1
trail.TextureMode = Enum.TextureMode.Static
trail.Lifetime = 0.3

-- Emit-only emitter with every enum the reader names and one attribute of every type.
local pe = Instance.new("ParticleEmitter")
pe.Name = "burst"
pe.Parent = a0
pe.Enabled = false
pe.Rate = 0
pe.Texture = "rbxassetid://1002"
pe.Lifetime = NumberRange.new(0.3, 0.35)
pe.Speed = NumberRange.new(4, 16.7)
pe.Size = NumberSequence.new({ NumberSequenceKeypoint.new(0, 1, 0.5), NumberSequenceKeypoint.new(1, 14) })
pe.Transparency = NumberSequence.new({ NumberSequenceKeypoint.new(0, 0), NumberSequenceKeypoint.new(1, 1) })
pe.Color = ColorSequence.new(Color3.fromRGB(123, 112, 248), Color3.fromRGB(253, 223, 158))
pe.LightEmission = 1
pe.ZOffset = 0.5
pe.FlipbookLayout = Enum.ParticleFlipbookLayout.Grid4x4
pe.FlipbookMode = Enum.ParticleFlipbookMode.OneShot
pe.Orientation = Enum.ParticleOrientation.VelocityPerpendicular
pe.EmissionDirection = Enum.NormalId.Front
pe.Shape = Enum.ParticleEmitterShape.Disc
pe.ShapeInOut = Enum.ParticleEmitterShapeInOut.Inward
pe.ShapeStyle = Enum.ParticleEmitterShapeStyle.Surface
pe:SetAttribute("EmitCount", 3)
pe:SetAttribute("Label", "slash")
pe:SetAttribute("On", true)
pe:SetAttribute("U", roblox.UDim.new(0.25, 7))
pe:SetAttribute("U2", roblox.UDim2.new(0.5, -3, 1.5, 12))
pe:SetAttribute("BC", roblox.BrickColor.new("Bright red"))
pe:SetAttribute("Col", Color3.new(1, 0.5, 0))
pe:SetAttribute("V2", Vector2.new(1, 2))
pe:SetAttribute("Size1", Vector3.new(35, 5, 35))
pe:SetAttribute("CFb", CFrame.new(1, 2, 3))
pe:SetAttribute("CFr", CFrame.new(4, 5, 6) * CFrame.fromOrientation(math.rad(10), math.rad(20), math.rad(30)))
pe:SetAttribute("En", Enum.Material.Neon)
pe:SetAttribute("NS", NumberSequence.new({ NumberSequenceKeypoint.new(0, 0), NumberSequenceKeypoint.new(1, 1) }))
pe:SetAttribute("CS", ColorSequence.new(Color3.new(1, 0, 0), Color3.new(0, 0, 1)))
pe:SetAttribute("NR", NumberRange.new(0.2, 0.4))
pe:SetAttribute("R", roblox.Rect.new(1, 2, 3, 4))
pe:SetAttribute("F", roblox.Font.new("rbxasset://fonts/families/GothamSSm.json", Enum.FontWeight.Bold,
	Enum.FontStyle.Italic))

-- The pack's MeshPart quirk: Transparency 3, CastShadow true, Anchored false.
local shell = Instance.new("MeshPart")
shell.Name = "shell"
shell.Parent = fx
shell.MeshId = "rbxassetid://1003"
shell.Material = Enum.Material.Glass
shell.Transparency = 3
shell.CastShadow = true
shell.Anchored = false
shell:SetAttribute("Transparency", 3)
shell:SetAttribute("EndTransparency", 1)

local ring = Instance.new("Part")
ring.Name = "ring"
ring.Parent = fx
local sm = Instance.new("SpecialMesh")
sm.Parent = ring
sm.MeshType = Enum.MeshType.Sphere
local decal = Instance.new("Decal")
decal.Parent = ring
decal.Face = Enum.NormalId.Top
decal.Texture = "rbxassetid://1004"

local hl = Instance.new("Highlight")
hl.Name = "glow"
hl.Parent = fx
hl.DepthMode = Enum.HighlightDepthMode.Occluded
hl.FillTransparency = 0.5

local snd = Instance.new("Sound")
snd.Name = "whoosh"
snd.Parent = fx
snd.SoundId = "rbxassetid://1005"
snd.RollOffMode = Enum.RollOffMode.Linear

-- Scripts: text only, never run. Each "-- flag" line must be hit by the security grep in
-- references/packs.md; the other lines must not.
local timeline = Instance.new("Script")
timeline.Name = "timeline"
timeline.Parent = fx
timeline.RunContext = Enum.RunContext.Server
timeline.Source = table.concat({
	"-- fixture timeline: text for the reader tests, never run",
	"local fx = script.Parent",
	"task.wait(0.25)",
	'local h = game:GetService("HttpService") -- flag',
	"local m = require(1234567) -- flag",
	'loadstring("return 1") -- flag',
	"local s = string.char(104, 105) -- flag",
	'local e = "\\104\\105" -- flag',
	'game.ReplicatedStorage.Remote:FireServer() -- flag',
	'local url = "https://example.invalid/webhook" -- flag',
	"getfenv(1) -- flag",
	"shared.x = 1 -- flag",
	"",
}, "\n")
local client = Instance.new("LocalScript")
client.Name = "client"
client.Parent = fx
client.Source = "-- clean client script\nlocal t = 0.3\n"
local empty = Instance.new("ModuleScript")
empty.Name = "empty"
empty.Parent = fx

local bin = roblox.serializeModel({ fx })
fs.writeFile(out .. "/fixture.rbxm", bin)
print(string.format("fixture.rbxm: %d bytes, %d axis-aligned attachments", #bin, n))
