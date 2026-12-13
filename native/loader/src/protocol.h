// kontakt-loader line protocol.
//
// stdin, UTF-8, one job per line: "<path to .nki>\t<path of the state file to write>".
// Windows file names cannot contain tabs or line breaks, so no quoting is needed.
// stdout, UTF-8, one JSON object per line:
//   {"event":"ready","plugin":"Kontakt 8","version":"8.8.0"}
//   {"event":"start","nki":"..."}
//   {"event":"result","nki":"...","status":"ok","bytes":364535,"seconds":9.5,"error":""}
//   {"event":"done","ok":1,"failed":0}
#pragma once

#include <string>
#include <vector>

namespace kontakt {

struct Job
{
	std::string nki;
	std::string out;
};

enum class Status
{
	Ok,           // state written
	NoDropTarget, // the editor never exposed an OLE drop target
	Rejected,     // the editor refused the file
	Unchanged,    // the state never changed: Kontakt did not load the file
	Timeout,      // the state kept changing until the timeout
	Error         // anything else (see "error")
};

struct Result
{
	std::string nki;
	Status status;
	size_t bytes;
	double seconds;
	std::string error;
};

bool parseJob (const std::string& line, Job& job);
std::string jsonEscape (const std::string& utf8);
const char* statusName (Status status);
std::string resultLine (const Result& result);
std::string startLine (const std::string& nki);
std::string readyLine (const std::string& plugin, const std::string& version);
std::string doneLine (int ok, int failed);

// u64 total length == size, u32 1, "hsin": what Kontakt's IComponent::getState writes.
bool isKontaktState (const std::vector<char>& data);

} // namespace kontakt
