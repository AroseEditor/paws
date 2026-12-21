-- name: cardfarm
-- author: paws
-- version: 1.0.0
-- desc: writes the games that are BOTH in your steam library and owned by your account, for paws' Card Farmer

-- what it does
--   reads every steam library's appmanifest_<appid>.acf files (that's "in the library"),
--   asks SLSsteam whether the logged-in account owns each app (CUser:isSubscribed - that's
--   "owned"), and writes the intersection to <SLSsteam config>/cache/farm-games.txt as
--   "appid<TAB>name" lines. paws' Card Farmer reads that file, so its list is exactly the
--   games you can actually farm.
--
-- what it does NOT do
--   it doesn't idle anything itself. SLSsteam parses IdleStatus when it loads the config, so a
--   Lua changing it at runtime can't start an idle session (setNode only changes memory, and
--   nothing re-reads it). paws does the idling: it keeps a libsteam_api process alive for the
--   chosen game, which is what steam counts as playing.
--
-- it only reads files and writes that one list, runs once per config load, and hooks nothing,
-- so it can't take steam down with it.

CardFarm = CardFarm or { setup = false }

if CardFarm.setup then
    return
end
CardFarm.setup = true

local function read_file(path)
    local f = io.open(path, "r")
    if not f then
        return nil
    end
    local text = f:read("*a")
    f:close()
    return text
end

local function write_file(path, text)
    local f = io.open(path, "w")
    if not f then
        return false
    end
    f:write(text)
    f:close()
    return true
end

local function exists(path)
    local f = io.open(path, "r")
    if f then
        f:close()
        return true
    end
    return false
end

local function config_dir()
    local appdata = os.getenv("APPDATA")
    if appdata then
        return appdata .. "\\SLSsteam"
    end
    local home = os.getenv("HOME")
    if not home then
        return nil
    end
    local xdg = os.getenv("XDG_CONFIG_HOME")
    if xdg and xdg ~= "" then
        return xdg .. "/SLSsteam"
    end
    return home .. "/.config/SLSsteam"
end

local function steam_roots()
    local out, seen = {}, {}
    local function add(path)
        if path and not seen[path] and exists(path .. "/steamapps/libraryfolders.vdf") then
            seen[path] = true
            out[#out + 1] = path
        end
    end

    local home = os.getenv("HOME")
    if home then
        add(home .. "/.steam/steam")
        add(home .. "/.local/share/Steam")
        add(home .. "/.steam/root")
    end
    local program_files = os.getenv("ProgramFiles(x86)") or os.getenv("ProgramFiles")
    if program_files then
        add(program_files .. "\\Steam")
    end
    return out
end

local function library_paths()
    local out, seen = {}, {}
    local function add(path)
        if path and path ~= "" and not seen[path] then
            seen[path] = true
            out[#out + 1] = path
        end
    end

    for _, root in ipairs(steam_roots()) do
        add(root)
        local text = read_file(root .. "/steamapps/libraryfolders.vdf")
        if text then
            for path in text:gmatch('"path"%s+"([^"]+)"') do
                add(path:gsub("\\\\", "\\"))
            end
        end
    end
    return out
end

local function library_apps()
    local apps = {}
    for _, library in ipairs(library_paths()) do
        local folder = library .. "/steamapps"
        local listing = io.popen('ls "' .. folder .. '" 2>/dev/null')
        if listing then
            for entry in listing:lines() do
                local appid = entry:match("^appmanifest_(%d+)%.acf$")
                if appid then
                    local text = read_file(folder .. "/" .. entry)
                    local name = text and text:match('"name"%s+"([^"]*)"') or appid
                    apps[appid] = name
                end
            end
            listing:close()
        end
    end
    return apps
end

local function rebuild()
    local user = SLS.steamEngine:getUser(0)
    if not user then
        log.warn("[cardfarm] steam isn't ready yet, no user")
        return
    end
    local rows, total = {}, 0
    for appid, name in pairs(library_apps()) do
        total = total + 1
        local ok, owned = pcall(function()
            return user:isSubscribed(tonumber(appid))
        end)
        if ok and owned then
            rows[#rows + 1] = appid .. "\t" .. name
        end
    end
    table.sort(rows, function(a, b)
        return tonumber(a:match("^(%d+)")) < tonumber(b:match("^(%d+)"))
    end)
    local directory = config_dir()
    if not directory then
        log.warn("[cardfarm] no config folder found")
        return
    end
    os.execute('mkdir -p "' .. directory:gsub("\\", "/") .. '/cache" 2>/dev/null')
    local path = directory .. "/cache/farm-games.txt"
    local body = "# cardfarm.lua: in your library AND owned by this account\n" .. table.concat(rows, "\n") .. "\n"
    if write_file(path, body) then
        log.info(string.format("[cardfarm] %d of %d library app(s) are owned - wrote %s", #rows, total, path))
    else
        log.warn("[cardfarm] couldn't write " .. path)
    end
end

SLS.registerCallback("SLSsteam::configLoaded", function()
    local ok, err = pcall(rebuild)
    if not ok then
        log.warn("[cardfarm] " .. tostring(err))
    end
end)
