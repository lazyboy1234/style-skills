--[[
	HitTimeline: one staged hit, timed like the references in references/timing.md.

	  rest -> charge (pulses that come faster) -> pre-flash -> dark gap -> one-frame PEAK
	  -> hit-stop -> shake -> hold -> decay -> an ending darker than the start

	Put this ModuleScript in ReplicatedStorage and call it from a LocalScript (camera and lighting
	are client side). It does not build any effect art. It places and fires complete effects from a
	free pack that you inspected and imported (see references/packs.md). The names below are
	placeholders: rename them to the parts of your pack.

	    ReplicatedStorage.VFX.Charge   aura or wind-up swirl around the caster (continuous emitters)
	    ReplicatedStorage.VFX.Burst    the hit burst (emitters with Enabled = false and an EmitCount attribute)
	    ReplicatedStorage.VFX.Hold     what stays on screen through the hold (pillar, ring, smoke)
	    ReplicatedStorage.VFX.Sparks   sparks that arc and fall

	Every beat is fired on a BindableEvent, so other layers (GroundContact cracks, sound, UI) run on
	the beat instead of on their own guessed delays:

	    local Hit = require(ReplicatedStorage.HitTimeline)
	    local Ground = require(ReplicatedStorage.GroundContact)
	    local params = Ground.params({ workspace.Stage })
	    -- speed 0.25 records at quarter speed; marker = 4 gives retime.py --marker its black frames
	    local run = Hit.new({ caster = casterModel, target = targetModel, speed = 0.25, marker = 4 })
	    run.beat.Event:Connect(function(name, pos)
	        if name == "hit" then
	            -- pass the same speed to every layer so it plays on the timeline's clock
	            Ground.crater(pos, params, { radius = 5, timeScale = run.speed })
	            Ground.cracks(pos, params, { startRadius = 5, timeScale = run.speed })
	            Ground.debris(pos, params, { timeScale = run.speed })
	        end
	    end)
	    run:play()

	Recording slowed: speed scales every wait, tween, emitter TimeScale and animation speed, and the
	peak is held for 1/speed rendered frames so the retimed clip keeps exactly one peak frame. The
	hit (burst, light, close camera) is applied on the same rendered frame as the peak grade.
	The marker option darkens the screen (exposure base - 5) before the timeline and restores the
	place's exposure before frame 0. Do not set the marker by hand before play(): play() reads the
	current exposure as the base.

	Tested: compiles with Luau (lune). Not yet run inside Roblox Studio.
]]

local Lighting = game:GetService("Lighting")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local TweenService = game:GetService("TweenService")
local Debris = game:GetService("Debris")
local Players = game:GetService("Players")

local Hit = {}
Hit.__index = Hit

-- Timeline in seconds from the start (real speed). Pass speed = 0.25 to Hit.new to record at quarter speed.
local T = {
	chargeStart = 0.3,
	pulses = { 0.3, 0.75, 1.05, 1.25, 1.38 }, -- 0.45, 0.3, 0.2, 0.13 s apart: they come faster
	preFlash = 1.40,
	gapStart = 1.45,
	hit = 1.75, -- dark gap 0.30 s
	hitStop = 0.07,
	holdEnd = 1.05, -- after the hit
	decayAt = 1.45, -- after the hit
	finalAt = 2.4, -- after the hit
	length = 4.6,
}
local PEAK = 1 / 60 -- the peak lasts one frame of timeline time

-- Brightness gain over rest at each key: {time, gain, easing style, easing direction}.
-- The peak is a single frame at 2.8x, then 1.9x, a hold that sags to 1.65x, decay, and 0.47x at the end.
local function gradeKeys()
	local H, F = T.hit, 1 / 60
	return {
		{ 0, 1 },
		{ 0.3, 1 },
		{ 1.38, 1.08, Enum.EasingStyle.Quad, Enum.EasingDirection.In },
		{ 1.40, 1.55, Enum.EasingStyle.Linear },
		{ 1.43, 1.55 },
		{ 1.47, 0.45, Enum.EasingStyle.Quad, Enum.EasingDirection.Out },
		{ H - 0.002, 0.45 },
		{ H, 2.8 }, -- shown for exactly one timeline frame by play(), then the hit-stop holds 1.9x
		{ H + F - 0.001, 2.8 },
		{ H + F, 1.9 },
		{ H + T.hitStop + 0.1, 1.9 },
		{ H + T.holdEnd, 1.65, Enum.EasingStyle.Sine, Enum.EasingDirection.InOut },
		{ H + T.decayAt, 1.0, Enum.EasingStyle.Quad, Enum.EasingDirection.Out },
		{ H + T.finalAt, 0.47, Enum.EasingStyle.Sine, Enum.EasingDirection.InOut },
	}
end

-- Gain at time t: eased between keys with TweenService:GetValue, plus a short decaying bump per pulse.
local function gainAt(keys, t: number): number
	local g = keys[#keys][2]
	for i = 1, #keys - 1 do
		local a, b = keys[i], keys[i + 1]
		if t >= a[1] and t < b[1] then
			local alpha = (t - a[1]) / (b[1] - a[1])
			local e = TweenService:GetValue(alpha, b[3] or Enum.EasingStyle.Linear, b[4] or Enum.EasingDirection.InOut)
			g = a[2] + (b[2] - a[2]) * e
			break
		end
	end
	for i, p in T.pulses do
		if t >= p and t < T.gapStart then
			g *= 1 + (0.05 + 0.025 * i) * math.exp(-(t - p) / 0.07) -- each pulse +7 to 18 %, fading in 0.07 s
		end
	end
	return g
end

-- Clone a pack effect, make it inert (no collisions, no queries, no shadows), place it, parent it.
local function place(name: string, cf: CFrame, life: number, speed: number): Instance?
	local folder = ReplicatedStorage:FindFirstChild("VFX")
	local template = folder and folder:FindFirstChild(name)
	if not template then
		warn("HitTimeline: missing ReplicatedStorage.VFX." .. name)
		return nil
	end
	local fx = template:Clone()
	for _, d in fx:GetDescendants() do
		if d:IsA("BasePart") then
			d.Anchored = true
			d.CanCollide = false
			d.CanQuery = false
			d.CanTouch = false
			d.CastShadow = false
		elseif d:IsA("ParticleEmitter") then
			d.TimeScale = speed -- slowed recording: particles run at the same slowed speed as the timeline
		elseif d:IsA("Script") or d:IsA("LocalScript") or d:IsA("ModuleScript") then
			d:Destroy() -- packs are used for their art only; never run a pack's scripts
		end
	end
	if fx:IsA("Model") then
		fx:PivotTo(cf)
	elseif fx:IsA("BasePart") then
		fx.CFrame = cf
	end
	fx.Parent = workspace
	Debris:AddItem(fx, life / speed)
	return fx
end

local function emitters(root: Instance?): { ParticleEmitter }
	local list = {}
	if root then
		for _, d in root:GetDescendants() do
			if d:IsA("ParticleEmitter") then
				table.insert(list, d)
			end
		end
	end
	return list
end

-- Burst emitters (Enabled = false) emit their EmitCount once; continuous ones are switched on.
local function fire(root: Instance?)
	for _, e in emitters(root) do
		if e.Enabled then
			continue
		end
		local n = e:GetAttribute("EmitCount")
		e:Emit(if typeof(n) == "number" then n else 16)
	end
end

local function stop(root: Instance?)
	for _, e in emitters(root) do
		e.Enabled = false
	end
end

function Hit.new(opt: { [string]: any })
	local self = setmetatable({}, Hit)
	self.caster = opt.caster :: Model
	self.target = opt.target :: Model
	self.camera = opt.camera or workspace.CurrentCamera
	self.speed = opt.speed or 1 -- 0.25 to record at quarter speed, then retime.py --slow 0.25
	-- Black capture marker for retime.py --marker: about this many frames of black in the final
	-- (retimed) clip, shown right before the timeline starts. nil or 0 = no marker.
	self.marker = opt.marker
	self.animations = opt.animations or {} -- { charge = "rbxassetid://...", release = "...", react = "..." }
	self.streakImage = opt.streakImage -- optional 2D streak texture for the hit frames
	self.beat = Instance.new("BindableEvent")
	return self
end

function Hit:_track(model: Model?, id: string?): AnimationTrack?
	if not model or not id then
		return nil
	end
	local hum = model:FindFirstChildOfClass("Humanoid")
	local animator = hum and hum:FindFirstChildOfClass("Animator")
	if not animator then
		return nil
	end
	local anim = Instance.new("Animation")
	anim.AnimationId = id
	local track = animator:LoadAnimation(anim)
	return track
end

function Hit:play()
	local S = self.speed
	local cam = self.camera
	local casterRoot = self.caster.PrimaryPart or self.caster:FindFirstChild("HumanoidRootPart") :: BasePart
	local targetRoot = self.target.PrimaryPart or self.target:FindFirstChild("HumanoidRootPart") :: BasePart
	local hitPos = targetRoot.Position
	local face = CFrame.lookAt(casterRoot.Position, Vector3.new(hitPos.X, casterRoot.Position.Y, hitPos.Z))

	-- grade objects: exposure drives the overall curve, color correction adds contrast on the peak.
	-- ev0 is the place's normal exposure. Do not set a marker by hand before play(): use opt.marker.
	local ev0 = Lighting.ExposureCompensation
	local cc = Instance.new("ColorCorrectionEffect")
	cc.Name = "HitGrade"
	cc.Parent = Lighting
	local light = Instance.new("PointLight")
	light.Brightness = 0
	light.Range = 26
	light.Shadows = true
	light.Color = Color3.fromRGB(235, 245, 255)
	light.Parent = targetRoot

	-- camera: a base CFrame and FOV we tween, plus shake added on top every frame
	cam.CameraType = Enum.CameraType.Scriptable
	local baseCF = Instance.new("CFrameValue")
	local fov = Instance.new("NumberValue")
	local mid = (casterRoot.Position + hitPos) / 2
	local side = face.RightVector * 14 + Vector3.new(0, 3.5, 0)
	baseCF.Value = CFrame.lookAt(mid + side - face.LookVector * 4, mid + Vector3.new(0, 1.5, 0))
	fov.Value = 62
	cam.CFrame = baseCF.Value
	cam.FieldOfView = fov.Value
	local function camTo(cf: CFrame, f: number, dur: number, style: Enum.EasingStyle?)
		local info = TweenInfo.new(dur * (1 / S), style or Enum.EasingStyle.Sine, Enum.EasingDirection.Out)
		TweenService:Create(baseCF, info, { Value = cf }):Play()
		TweenService:Create(fov, info, { Value = f }):Play()
	end

	-- BLACK MARKER: the screen goes black (exposure ev0 - 5) for enough rendered frames that the
	-- retimed clip has about `marker` black frames, then the place's exposure comes back on the
	-- frame before the timeline starts. Nothing from the effect exists yet.
	if self.marker and self.marker > 0 then
		Lighting.ExposureCompensation = ev0 - 5
		for _ = 1, math.ceil(self.marker / S) do
			RunService.RenderStepped:Wait()
		end
		Lighting.ExposureCompensation = ev0
	end

	local keys = gradeKeys()
	local peakGain = gainAt(keys, T.hit) -- 2.8x
	local afterPeakGain = gainAt(keys, T.hit + PEAK) -- 1.9x, held through the hit-stop
	-- The peak lasts one frame of timeline time: 1 rendered frame at speed 1, 4 at speed 0.25,
	-- so the retimed clip keeps exactly one peak frame either way.
	local peakFrames = math.max(1, math.round(1 / S))

	local chargeTrack = self:_track(self.caster, self.animations.charge)
	local releaseTrack = self:_track(self.caster, self.animations.release)
	local reactTrack = self:_track(self.target, self.animations.react)
	local tracks = { chargeTrack, releaseTrack, reactTrack }
	local charge, burst, hold, sparks, streak

	local function grade(g: number)
		Lighting.ExposureCompensation = ev0 + math.log(math.max(g, 0.05), 2)
		cc.Contrast = math.clamp((g - 1) * 0.12, 0, 0.25)
		cc.Saturation = math.clamp((g - 1.5) * -0.15, -0.3, 0) -- the brightest beats lean white, not neon
	end

	-- HIT: burst, light, target reaction and the close camera. Runs inside RenderStepped on the first
	-- frame that reaches T.hit, before that frame's grade and camera are set, so the bright frame
	-- is the frame that shows the hit (task.wait threads resume later in the frame, on Heartbeat).
	local function applyHit()
		self.beat:Fire("hit", hitPos)
		burst = place("Burst", CFrame.new(hitPos), T.length, S)
		hold = place("Hold", CFrame.new(hitPos), T.length, S)
		sparks = place("Sparks", CFrame.new(hitPos), 2, S)
		fire(burst)
		fire(hold)
		fire(sparks)
		light.Brightness = 9
		if reactTrack then
			reactTrack:Play(0, 1, S)
		end
		baseCF.Value = CFrame.lookAt(hitPos + face.RightVector * 6 + Vector3.new(0, 2, 0) - face.LookVector * 3, hitPos + Vector3.new(0, 1.5, 0))
		fov.Value = 44
		streak = self:_streaks()
	end

	-- HIT-STOP: particles and animation freeze for T.hitStop of timeline time (T.hitStop / S real seconds).
	local frozen = {}
	local function freeze()
		for _, root in { charge, burst, hold, sparks } do
			for _, e in emitters(root) do
				table.insert(frozen, e)
				e.TimeScale = 0
			end
		end
		for _, tr in tracks do
			if tr then
				tr:AdjustSpeed(0)
			end
		end
	end
	local function unfreeze()
		for _, e in frozen do
			if e.Parent then
				e.TimeScale = S
			end
		end
		for _, tr in tracks do
			if tr then
				tr:AdjustSpeed(S)
			end
		end
		if streak then
			streak:Destroy()
		end
	end

	local t0 = os.clock()
	local frozenFor = 0 -- seconds of hit-stop already spent (the timeline clock does not advance during it)
	local stopUntil = -1
	local hitState = "wait" -- wait -> peak -> stopped -> released
	local peakShown = 0
	local shakeFrom, shakeDur, shakeAmp = -1, 0.35, 0.6
	local conn = RunService.RenderStepped:Connect(function()
		local now = os.clock()
		if hitState == "stopped" then
			if now < stopUntil then
				grade(afterPeakGain) -- hold the after-peak level, never the peak
				return -- camera and effects hold still
			end
			hitState = "released"
			unfreeze()
			shakeFrom = T.hit + PEAK
			self.beat:Fire("release", hitPos)
		end
		local t = (now - t0) * S - frozenFor
		local g
		if hitState == "wait" and t >= T.hit then
			hitState = "peak"
			applyHit()
		end
		if hitState == "peak" then
			if peakShown >= peakFrames then
				-- the peak frame(s) are done: start the hit-stop on the after-peak level
				hitState = "stopped"
				freeze()
				stopUntil = now + T.hitStop / S
				frozenFor += T.hitStop
				grade(afterPeakGain)
				cam.CFrame = baseCF.Value
				cam.FieldOfView = fov.Value
				return
			end
			peakShown += 1
			g = peakGain
		else
			g = gainAt(keys, t)
		end
		grade(g)
		local offset = CFrame.identity
		if shakeFrom >= 0 and t >= shakeFrom and t < shakeFrom + shakeDur then
			local k = (1 - (t - shakeFrom) / shakeDur) ^ 2
			local n = t * 38
			offset = CFrame.new(math.noise(n, 1.7) * shakeAmp * k, math.noise(n, 9.1) * shakeAmp * k, 0)
				* CFrame.Angles(0, 0, math.noise(n, 4.4) * 0.02 * k)
		end
		cam.CFrame = baseCF.Value * offset
		cam.FieldOfView = fov.Value
	end)

	local function at(time: number)
		-- wait until timeline time `time` (in real-speed seconds), counting hit-stop
		while (os.clock() - t0) * S - frozenFor < time or os.clock() < stopUntil do
			task.wait()
		end
	end

	-- CHARGE: aura on the caster, camera pushes in slowly
	at(T.chargeStart)
	self.beat:Fire("charge", casterRoot.Position)
	charge = place("Charge", casterRoot.CFrame, T.length, S)
	if chargeTrack then
		chargeTrack:Play(0.1, 1, S)
	end
	camTo(CFrame.lookAt(mid + side * 0.7 - face.LookVector * 2, mid + Vector3.new(0, 1.5, 0)), 52, T.gapStart - T.chargeStart)

	for i, p in T.pulses do
		at(p)
		self.beat:Fire("pulse", casterRoot.Position, i)
		fire(charge)
	end

	-- PRE-FLASH then DARK GAP: the set drops below rest while the caster commits
	at(T.preFlash)
	self.beat:Fire("preflash", casterRoot.Position)
	at(T.gapStart)
	self.beat:Fire("gap", casterRoot.Position)
	stop(charge)
	if releaseTrack then
		releaseTrack:Play(0.05, 1, S)
	end

	-- HIT, PEAK and HIT-STOP run inside RenderStepped (above). Wait here until the hit-stop is over.
	while hitState ~= "released" do
		task.wait()
	end

	-- SHAKE + PULL BACK: camera pulls back to show the whole blast, then settles off axis
	camTo(CFrame.lookAt(hitPos + face.RightVector * 18 + Vector3.new(0, 6, 0) - face.LookVector * 10, hitPos + Vector3.new(0, 4, 0)), 66, 0.7)
	TweenService:Create(light, TweenInfo.new(T.decayAt / S, Enum.EasingStyle.Quad, Enum.EasingDirection.Out), { Brightness = 2.5 }):Play()

	at(T.hit + T.holdEnd)
	self.beat:Fire("holdEnd", hitPos)
	camTo(CFrame.lookAt(hitPos + face.RightVector * 15 - face.LookVector * 14 + Vector3.new(0, 5, 0), hitPos + Vector3.new(0, 2, 0)), 60, 1.5)

	at(T.hit + T.decayAt)
	self.beat:Fire("decay", hitPos)
	stop(hold)
	TweenService:Create(light, TweenInfo.new(0.8 / S), { Brightness = 0 }):Play()

	at(T.length)
	self.beat:Fire("done", hitPos)
	conn:Disconnect()
	Lighting.ExposureCompensation = ev0
	cc:Destroy()
	light:Destroy()
	baseCF:Destroy()
	fov:Destroy()
end

-- Short 2D streak layer for the hit frames: a few thin bright lines on a ScreenGui, removed after hit-stop.
function Hit:_streaks(): ScreenGui?
	if not self.streakImage then
		return nil
	end
	local player = Players.LocalPlayer
	if not player then
		return nil
	end
	local gui = Instance.new("ScreenGui")
	gui.Name = "HitStreaks"
	gui.IgnoreGuiInset = true
	gui.ResetOnSpawn = false
	local rng = Random.new()
	for _ = 1, 6 do
		local img = Instance.new("ImageLabel")
		img.BackgroundTransparency = 1
		img.Image = self.streakImage
		img.ImageTransparency = rng:NextNumber(0.1, 0.4)
		img.AnchorPoint = Vector2.new(0.5, 0.5)
		img.Position = UDim2.fromScale(0.5 + rng:NextNumber(-0.2, 0.2), 0.5 + rng:NextNumber(-0.15, 0.15))
		img.Size = UDim2.fromScale(rng:NextNumber(0.3, 0.6), 0.02)
		img.Rotation = rng:NextNumber(-35, 35)
		img.Parent = gui
	end
	gui.Parent = player:WaitForChild("PlayerGui")
	return gui
end

return Hit
