--[[
	GroundContact: marks that sit on the real ground (crater slabs, growing cracks, debris that lands).

	Put this ModuleScript in ReplicatedStorage and require it from the client script that plays the hit.
	Everything is raycast against the stage you pass in, so slabs and cracks follow slopes, steps and
	uneven floors instead of floating at one height. Nothing is upright: slabs lie flat or tilt outward
	with the surface, cracks are long thin dark strips, rocks land and settle on their flat side.

	Call these on the beat signal of the hit (see HitTimeline.luau), not on a guessed delay, so every
	mark is born on camera. The turf should be whole on the frame before.

	    local Ground = require(ReplicatedStorage.GroundContact)
	    local params = Ground.params({ workspace.Stage })
	    Ground.crater(hitPos, params, { radius = 5, timeScale = run.speed })
	    Ground.cracks(hitPos, params, { count = 7, startRadius = 5, timeScale = run.speed })
	    Ground.debris(hitPos, params, { count = 14, timeScale = run.speed })

	timeScale is the timeline speed (HitTimeline's speed, 0.25 when you record at quarter speed,
	default 1). Every tween, delay, wait, lifetime and the debris motion run at that speed, so the
	ground plays in step with the rest of the hit and lands at the right speed after retime.py.
	These marks do not freeze during the hit-stop; call them on the "release" beat instead of "hit"
	if you want them to wait for it.

	Tested: compiles with Luau (lune). Not yet run inside Roblox Studio.
]]

local TweenService = game:GetService("TweenService")
local RunService = game:GetService("RunService")
local Debris = game:GetService("Debris")

local Ground = {}

local CAST_UP = 12 -- start the ray this far above the point
local CAST_DOWN = 30 -- and cast this far down

local function fxPart(): Part
	local p = Instance.new("Part")
	p.Anchored = true
	p.CanCollide = false
	p.CanQuery = false -- our own marks never block the next raycast
	p.CanTouch = false
	p.CastShadow = false
	p.TopSurface = Enum.SurfaceType.Smooth
	p.BottomSurface = Enum.SurfaceType.Smooth
	return p
end

-- Raycast params that only see the stage (the floor, rocks, steps), never characters or effects.
function Ground.params(include: { Instance }): RaycastParams
	local rp = RaycastParams.new()
	rp.FilterType = Enum.RaycastFilterType.Include
	rp.FilterDescendantsInstances = include
	rp.IgnoreWater = true
	return rp
end

-- Ground point and surface normal under a position, or nil where there is no ground (a ledge, a hole).
function Ground.groundAt(pos: Vector3, rp: RaycastParams): (Vector3?, Vector3?, BasePart?)
	local hit = workspace:Raycast(pos + Vector3.new(0, CAST_UP, 0), Vector3.new(0, -CAST_DOWN, 0), rp)
	if not hit then
		return nil, nil, nil
	end
	return hit.Position, hit.Normal, hit.Instance :: BasePart
end

-- A CFrame at pos whose up axis is the surface normal, facing `forward` as closely as the surface allows.
function Ground.onSurface(pos: Vector3, normal: Vector3, forward: Vector3): CFrame
	local fwd = forward - normal * forward:Dot(normal)
	if fwd.Magnitude < 1e-3 then
		fwd = Vector3.new(0, 0, -1) - normal * (-normal.Z)
	end
	fwd = fwd.Unit
	local right = fwd:Cross(normal).Unit
	return CFrame.fromMatrix(pos, right, normal)
end

--[[
	Crater: a double ring of broken floor plates around the hit. Each plate is placed on the ground under
	its own spot, tilted outward with the surface (rim lift), and pops up from below the floor in a few
	frames. Plates are dropped where the ray finds no ground. The ring heals after `life` seconds.
	Ring segment length is circumference / count so the plates touch edge to edge.
]]
function Ground.crater(center: Vector3, rp: RaycastParams, opt: { [string]: any }?)
	local o = opt or {}
	local radius = o.radius or 5
	local count = o.count or 16
	local tilt = math.rad(o.tiltDeg or 24)
	local life = o.life or 2.5
	local ts = o.timeScale or 1
	local color = o.color or Color3.fromRGB(58, 54, 50)
	local material = o.material or Enum.Material.Slate
	local folder = Instance.new("Folder")
	folder.Name = "Crater"
	folder.Parent = workspace
	for ring = 1, 2 do
		local r = ring == 1 and radius or radius * 1.55
		local len = 2 * math.pi * r / count
		local thick = ring == 1 and 0.9 or 0.6
		for i = 1, count do
			local a = (i + (ring - 1) * 0.5) / count * 2 * math.pi
			local out = Vector3.new(math.cos(a), 0, math.sin(a))
			local gp, gn = Ground.groundAt(center + out * r, rp)
			if gp and gn then
				local slab = fxPart()
				slab.Size = Vector3.new(len * 1.05, thick, r * 0.45)
				slab.Color = color
				slab.Material = material
				-- face outward, then tilt the outer edge up around the ring's tangent
				local base = Ground.onSurface(gp, gn, out)
				local rim = base * CFrame.Angles((ring == 1 and 1 or 0.5) * tilt, 0, 0)
				local final = rim * CFrame.new(0, -thick * 0.25, 0)
				slab.CFrame = final * CFrame.new(0, -thick * 2, 0) -- start under the floor
				slab.Parent = folder
				TweenService:Create(slab, TweenInfo.new(0.08 / ts, Enum.EasingStyle.Quad, Enum.EasingDirection.Out), { CFrame = final }):Play()
				task.delay(life / ts, function()
					TweenService:Create(slab, TweenInfo.new(0.6 / ts, Enum.EasingStyle.Quad, Enum.EasingDirection.In), {
						CFrame = final * CFrame.new(0, -thick * 2, 0),
					}):Play()
				end)
			end
		end
	end
	Debris:AddItem(folder, (life + 0.8) / ts)
	return folder
end

--[[
	Cracks: long thin dark strips that grow out from the crater rim along the real ground.
	Each crack is a chain of short segments; both ends of every segment are raycast, and the segment
	is laid between them with CFrame.lookAt, so it bends over slopes and steps. Segments appear one by
	one over `growTime`, so the crack visibly runs outward. Transparency stays 0 (a flat dark mark).
]]
function Ground.cracks(center: Vector3, rp: RaycastParams, opt: { [string]: any }?)
	local o = opt or {}
	local count = o.count or 7
	local startRadius = o.startRadius or 4
	local length = o.length or 16
	local segs = o.segments or 9
	local width = o.width or 0.22
	local growTime = o.growTime or 0.35
	local life = o.life or 3
	local ts = o.timeScale or 1
	local color = o.color or Color3.fromRGB(18, 16, 15)
	local rng = Random.new(o.seed or os.clock() * 1000)
	local folder = Instance.new("Folder")
	folder.Name = "Cracks"
	folder.Parent = workspace
	for c = 1, count do
		local heading = (c / count) * 2 * math.pi + rng:NextNumber(-0.25, 0.25)
		task.spawn(function()
			local dir = Vector3.new(math.cos(heading), 0, math.sin(heading))
			local p = center + dir * startRadius
			local prev, prevN = Ground.groundAt(p, rp)
			if not prev then
				return
			end
			local step = length / segs
			for s = 1, segs do
				heading += rng:NextNumber(-0.35, 0.35) -- wander a little
				dir = Vector3.new(math.cos(heading), 0, math.sin(heading))
				p = p + dir * step
				local gp, gn = Ground.groundAt(p, rp)
				if not gp or not prevN then
					break -- the ground ends (ledge): the crack stops
				end
				local a = prev + prevN * 0.03
				local b = gp + gn * 0.03
				local seg = fxPart()
				local w = width * (1 - (s - 1) / segs * 0.7) -- taper toward the tip
				seg.Size = Vector3.new(w, 0.04, (b - a).Magnitude + w)
				seg.Color = color
				seg.Material = Enum.Material.SmoothPlastic
				seg.Transparency = 0
				seg.CFrame = CFrame.lookAt((a + b) / 2, b, gn)
				seg.Parent = folder
				prev, prevN = gp, gn
				task.wait(growTime / segs / ts)
			end
		end)
	end
	Debris:AddItem(folder, life / ts)
	return folder
end

--[[
	Debris: flat rocks thrown out on arcs. Each rock is moved every frame with gravity; a ray along
	its motion this frame finds the ground, and on contact the rock is set on the surface on its flat
	side, tilted with the normal. Rocks that fly off the stage are removed.
]]
function Ground.debris(center: Vector3, rp: RaycastParams, opt: { [string]: any }?)
	local o = opt or {}
	local count = o.count or 12
	local speed = o.speed or 38
	local gravity = o.gravity or 120
	local life = o.life or 3
	local ts = o.timeScale or 1
	local color = o.color or Color3.fromRGB(70, 66, 60)
	local rng = Random.new(o.seed or os.clock() * 1000 + 7)
	local folder = Instance.new("Folder")
	folder.Name = "Debris"
	folder.Parent = workspace
	local rocks = {}
	for _ = 1, count do
		local rock = fxPart()
		local s = rng:NextNumber(0.5, 1.4)
		rock.Size = Vector3.new(s * 1.3, s * 0.45, s) -- flat, never a spike
		rock.Color = color
		rock.Material = Enum.Material.Slate
		local a = rng:NextNumber(0, 2 * math.pi)
		local up = rng:NextNumber(0.55, 0.95)
		local v = (Vector3.new(math.cos(a), 0, math.sin(a)) * math.sqrt(1 - up * up) + Vector3.new(0, up, 0)) * speed * rng:NextNumber(0.5, 1)
		rock.CFrame = CFrame.new(center + Vector3.new(0, 0.6, 0)) * CFrame.Angles(rng:NextNumber(0, 6.28), rng:NextNumber(0, 6.28), 0)
		rock.Parent = folder
		table.insert(rocks, { part = rock, vel = v, spin = Vector3.new(rng:NextNumber(-9, 9), rng:NextNumber(-9, 9), rng:NextNumber(-9, 9)), landed = false })
	end
	local conn
	conn = RunService.Heartbeat:Connect(function(realDt)
		local dt = realDt * ts -- timeline seconds this frame
		local flying = 0
		for _, r in rocks do
			if not r.landed and r.part.Parent then
				flying += 1
				local pos = r.part.Position
				r.vel -= Vector3.new(0, gravity * dt, 0)
				local move = r.vel * dt
				local hit = workspace:Raycast(pos, move, rp)
				if hit then
					r.landed = true
					local yaw = Vector3.new(r.vel.X, 0, r.vel.Z)
					local cf = Ground.onSurface(hit.Position, hit.Normal, yaw.Magnitude > 0 and yaw or Vector3.zAxis)
					r.part.CFrame = cf * CFrame.new(0, r.part.Size.Y * 0.35, 0) -- sit on the flat side, slightly sunk
				elseif pos.Y < center.Y - CAST_DOWN then
					r.part:Destroy()
				else
					r.part.CFrame = (r.part.CFrame + move) * CFrame.Angles(r.spin.X * dt, r.spin.Y * dt, r.spin.Z * dt)
				end
			end
		end
		if flying == 0 then
			conn:Disconnect()
		end
	end)
	task.delay(life / ts, function()
		if conn.Connected then
			conn:Disconnect()
		end
	end)
	Debris:AddItem(folder, life / ts)
	return folder
end

return Ground
