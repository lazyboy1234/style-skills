-- Second offline reader for Roblox VFX .rbxm files, built on lune's roblox library (tested with lune 0.11.1).
-- It deserializes only and executes nothing from the file. It covers what the Python reader leaves out
-- (any property type, enum names, Content ids) and serves as the cross-check for it.
-- Usage (no Studio, network denied):
--   sandbox-exec -p '(version 1)(allow default)(deny network*)' lune run scripts/pack-inspect/lune_vfx_dump.luau <out_dir> <file.rbxm> ...
-- Writes <out_dir>/<file>.rbxm.lune.json per file. Exit 0 when all are clean, 4 when a property could not be read, 5 when a file failed to deserialize.
-- Written for an offline pack test (2026-11-30), with two workarounds kept:
-- 1. lune 0.11.1 has no default for Texture, MeshId, SoundId and Attachment Position/Orientation, so it falls back to
--    TextureContent, MeshContent, AudioContent and CFrame.
-- 2. Non-UTF-8 strings are escaped as \xNN before JSON encoding.
-- Added in the 2026-11-30 fix pass: Beam/Trail rows carry Attachment0_cframe/Attachment1_cframe (the target's own
-- CFrame, because sibling Attachments often share a name), and an empty Content is written as "" (not "Content(None)").
local fs = require("@lune/fs")
local serde = require("@lune/serde")
local roblox = require("@lune/roblox")
local process = require("@lune/process")

local PROPS = {
	ParticleEmitter = { "Enabled", "Texture", "Rate", "Lifetime", "Speed", "SpreadAngle", "Rotation", "RotSpeed",
		"Size", "Transparency", "Color", "LightEmission", "LightInfluence", "Brightness", "ZOffset", "Orientation",
		"EmissionDirection", "Shape", "Drag", "Acceleration", "LockedToPart", "TimeScale", "Squash",
		"FlipbookLayout", "FlipbookMode", "FlipbookFramerate", "FlipbookStartRandom" },
	Beam = { "Enabled", "Texture", "TextureMode", "TextureLength", "TextureSpeed", "Width0", "Width1", "CurveSize0",
		"CurveSize1", "Segments", "FaceCamera", "Color", "Transparency", "LightEmission", "LightInfluence",
		"Brightness", "ZOffset", "Attachment0", "Attachment1" },
	Trail = { "Enabled", "Texture", "TextureMode", "TextureLength", "Lifetime", "MinLength", "MaxLength", "WidthScale",
		"Color", "Transparency", "LightEmission", "LightInfluence", "Brightness", "FaceCamera", "Attachment0",
		"Attachment1" },
	Attachment = { "Position", "Orientation" },
	MeshPart = { "MeshId", "TextureID", "Size", "Color", "Material", "Transparency", "Anchored", "CanCollide",
		"CastShadow" },
	Part = { "Size", "Color", "Material", "Transparency", "Anchored", "CanCollide", "CastShadow", "Shape" },
	SpecialMesh = { "MeshType", "MeshId", "TextureId", "Scale" },
	Highlight = { "FillColor", "FillTransparency", "OutlineColor", "OutlineTransparency", "DepthMode", "Enabled" },
	PointLight = { "Brightness", "Range", "Color", "Enabled" },
	Decal = { "Texture", "Transparency", "Face" },
	Sound = { "SoundId", "Volume", "PlaybackSpeed" },
	Script = {}, LocalScript = {}, ModuleScript = {},
}

local path -- defined below; enc uses it for Ref properties (Beam.Attachment0 ...)

local function enc(v)
	local t = typeof(v)
	if t == "number" then
		return math.round(v * 10000) / 10000
	elseif t == "boolean" or t == "nil" then
		return v
	elseif t == "string" then
		if utf8.len(v) then return v end
		return (string.gsub(v, "[\128-\255]", function(c) return string.format("\\x%02x", string.byte(c)) end))
	elseif t == "NumberSequence" then
		local o = {}
		for _, k in v.Keypoints do
			table.insert(o, { enc(k.Time), enc(k.Value), enc(k.Envelope) })
		end
		return o
	elseif t == "ColorSequence" then
		local o = {}
		for _, k in v.Keypoints do
			table.insert(o, { enc(k.Time), "#" .. k.Value:ToHex() })
		end
		return o
	elseif t == "NumberRange" then
		return { enc(v.Min), enc(v.Max) }
	elseif t == "Color3" then
		return "#" .. v:ToHex()
	elseif t == "Vector3" then
		return { enc(v.X), enc(v.Y), enc(v.Z) }
	elseif t == "Vector2" then
		return { enc(v.X), enc(v.Y) }
	elseif t == "EnumItem" then
		return tostring(v)
	elseif t == "Content" then
		-- An empty Content prints as "Content(None)": write "" for it, as the Python reader does.
		if v.Uri then return v.Uri end
		local s = tostring(v)
		return if s == "Content(None)" then "" else s
	elseif t == "CFrame" then
		local rx, ry, rz = v:ToOrientation()
		return { pos = enc(v.Position), ori = { enc(math.deg(rx)), enc(math.deg(ry)), enc(math.deg(rz)) } }
	elseif t == "Instance" then
		return path(v)
	else
		return tostring(v)
	end
end

path = function(i)
	local s = {}
	local c = i
	while c do
		table.insert(s, 1, enc(c.Name))
		c = c.Parent
	end
	return table.concat(s, "/")
end

local outDir = process.args[1]
if not outDir or #process.args < 2 then
	print("usage: lune run scripts/pack-inspect/lune_vfx_dump.luau <out_dir> <file.rbxm> ...")
	process.exit(2)
end
local failedFiles, totalErrs = 0, 0
for idx = 2, #process.args do
	local file = process.args[idx]
	local base = string.match(file, "[^/]+$")
	local ok, roots = pcall(roblox.deserializeModel, fs.readFile(file))
	if not ok then
		print(base .. ": DESERIALIZE FAILED " .. tostring(roots))
		failedFiles += 1
		continue
	end
	local rows, counts, errs = {}, {}, 0
	local function visit(inst)
		counts[inst.ClassName] = (counts[inst.ClassName] or 0) + 1
		local list = PROPS[inst.ClassName]
		if list then
			local row = { path = path(inst), class = inst.ClassName }
			for _, p in list do
				local okp, val = pcall(function()
					return (inst :: any)[p]
				end)
				if not okp then
					local alt = ({ Texture = "TextureContent", TextureID = "TextureContent", TextureId = "TextureContent",
						MeshId = "MeshContent", SoundId = "AudioContent", Position = "CFrame", Orientation = "CFrame" })[p]
					if alt then
						okp, val = pcall(function()
							return (inst :: any)[alt]
						end)
					end
				end
				if okp then
					row[p] = enc(val)
				else
					row[p] = "<err>"
					errs += 1
				end
			end
			if inst.ClassName == "Beam" or inst.ClassName == "Trail" then
				-- Sibling names repeat (two Attachments both called "Attachment"), so also give each target's
				-- own CFrame, like the Python reader's <prop>_cframe keys.
				for _, p in { "Attachment0", "Attachment1" } do
					local okr, target = pcall(function()
						return (inst :: any)[p]
					end)
					if okr and target and target:IsA("Attachment") then
						local okc, cf = pcall(function()
							return target.CFrame
						end)
						if okc then
							row[p .. "_cframe"] = enc(cf)
						else
							row[p .. "_cframe"] = "<err>"
							errs += 1
						end
					end
				end
			end
			local oka, attrs = pcall(function()
				return inst:GetAttributes()
			end)
			if oka and next(attrs) then
				local a = {}
				for k, v in attrs do
					a[k] = enc(v)
				end
				row.Attributes = a
			end
			if inst:IsA("LuaSourceContainer") then
				local src = (inst :: any).Source
				row.SourceBytes = #src
			end
			table.insert(rows, row)
		end
		for _, ch in inst:GetChildren() do
			visit(ch)
		end
	end
	for _, r in roots do
		visit(r)
	end
	fs.writeFile(outDir .. "/" .. base .. ".lune.json",
		serde.encode("json", { file = base, reader = _VERSION, class_counts = counts, prop_read_errors = errs,
			instances = rows }, true))
	local n = 0
	for _, v in counts do
		n += v
	end
	print(string.format("%s: %d instances, %d emitters, %d beams, %d trails, %d prop errors", base, n,
		counts.ParticleEmitter or 0, counts.Beam or 0, counts.Trail or 0, errs))
	if errs > 0 then
		print(string.format("WARNING: %s: %d properties could not be read; they are marked <err> in the JSON", base, errs))
	end
	totalErrs += errs
end
if failedFiles > 0 then
	process.exit(5)
elseif totalErrs > 0 then
	process.exit(4)
end
