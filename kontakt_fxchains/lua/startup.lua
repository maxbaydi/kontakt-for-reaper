-- kontakt-fxchains: keeps the Kontakt instruments in REAPER's FX browser up to date.
-- Installed by `kontakt-fxchains install` and run from Scripts\__startup.lua at every REAPER start.
-- It must return at once: the real work runs in a background process without a window.

local command = [==[{{COMMAND}}]==]
local data = (os.getenv("LOCALAPPDATA") or "") .. "\\kontakt-fxchains"
local chunk_path = reaper.GetResourcePath() .. "\\kontakt-fxchains-track.chunk"

local function read(path)
  local file = io.open(path, "rb")
  if not file then return nil end
  local text = file:read("a")
  file:close()
  return text
end

-- 1. The previous background run found no block template for this Kontakt version: capture one from
--    a temporary track (added and removed again, outside the undo history).
local plugin = read(data .. "\\need-template.txt")
plugin = plugin and plugin:match("^%s*(.-)%s*$")
if plugin and plugin ~= "" and not read(chunk_path) then
  reaper.PreventUIRefresh(1)
  local index = reaper.CountTracks(0)
  reaper.InsertTrackAtIndex(index, false)
  local track = reaper.GetTrack(0, index)
  if reaper.TrackFX_AddByName(track, plugin, false, -1) >= 0 then
    local ok, chunk = reaper.GetTrackStateChunk(track, "", false)
    local file = ok and io.open(chunk_path, "wb")
    if file then
      file:write(chunk)
      file:close()
    end
  end
  reaper.DeleteTrack(track)
  reaper.PreventUIRefresh(-1)
end

-- 2. Show once what the last background update did.
local status = read(data .. "\\status.txt")
if status then
  local stamp, message = status:match("^(%d+)\t(.-)%s*$")
  if stamp and message ~= "" and stamp ~= reaper.GetExtState("kontakt-fxchains", "shown") then
    reaper.ShowConsoleMsg("Kontakt FX chains: " .. message .. "\n")
    reaper.SetExtState("kontakt-fxchains", "shown", stamp, true)
  end
end

-- 3. Start the background check for this REAPER (portable installs included): no wait, no window.
reaper.ExecProcess(command .. ' --reaper-dir "' .. reaper.GetResourcePath() .. '"', -1)
