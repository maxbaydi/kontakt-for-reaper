-- kontakt-fxchains: captures the REAPER chunk of a fresh Kontakt 8 (VST3) instance.
-- The generator takes the plug-in line, pin map header and trailer from it
-- ("py -3.12 -m kontakt_fxchains capture-template"). Re-run after a REAPER or Kontakt update
-- changes how REAPER stores Kontakt.
-- Run it from REAPER (Actions > Show action list > New action > Load ReaScript) or through
-- reaper-daemon's run_script. It adds a temporary track and deletes it again.

local PLUGIN = "VST3i:Kontakt 8 (Native Instruments)"
local out = reaper.GetResourcePath() .. "\\kontakt-fxchains-track.chunk"

reaper.Undo_BeginBlock()
reaper.PreventUIRefresh(1)
local index = reaper.CountTracks(0)
reaper.InsertTrackAtIndex(index, false)
local track = reaper.GetTrack(0, index)

local ok, err = pcall(function()
  if reaper.TrackFX_AddByName(track, PLUGIN, false, -1) < 0 then
    error("Kontakt 8 (VST3) не найден среди плагинов REAPER")
  end
  local got, chunk = reaper.GetTrackStateChunk(track, "", false)
  if not got then error("REAPER не отдал чанк дорожки") end
  local file = assert(io.open(out, "wb"))
  file:write(chunk)
  file:close()
end)

reaper.DeleteTrack(track)
reaper.PreventUIRefresh(-1)
reaper.Undo_EndBlock("kontakt-fxchains: снять шаблон Kontakt", -1)

if not ok then
  reaper.ShowConsoleMsg("kontakt-fxchains: " .. tostring(err) .. "\n")
  error(err)
end
reaper.ShowConsoleMsg("kontakt-fxchains: чанк записан в " .. out .. "\n")
return out
