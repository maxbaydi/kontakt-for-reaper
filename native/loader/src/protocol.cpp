#include "protocol.h"

#include <cstdint>
#include <cstdio>
#include <cstring>

namespace kontakt {

bool parseJob (const std::string& line, Job& job)
{
	std::string text = line;
	while (!text.empty () && (text.back () == '\r' || text.back () == '\n'))
		text.pop_back ();
	auto tab = text.find ('\t');
	if (tab == std::string::npos || text.find ('\t', tab + 1) != std::string::npos)
		return false;
	job.nki = text.substr (0, tab);
	job.out = text.substr (tab + 1);
	return !job.nki.empty () && !job.out.empty ();
}

std::string jsonEscape (const std::string& utf8)
{
	std::string out;
	out.reserve (utf8.size () + 8);
	for (unsigned char c : utf8)
	{
		switch (c)
		{
			case '"': out += "\\\""; break;
			case '\\': out += "\\\\"; break;
			case '\n': out += "\\n"; break;
			case '\r': out += "\\r"; break;
			case '\t': out += "\\t"; break;
			default:
				if (c < 0x20)
				{
					char buffer[8];
					std::snprintf (buffer, sizeof (buffer), "\\u%04x", c);
					out += buffer;
				}
				else
					out += static_cast<char> (c);
		}
	}
	return out;
}

const char* statusName (Status status)
{
	switch (status)
	{
		case Status::Ok: return "ok";
		case Status::NoDropTarget: return "no_drop_target";
		case Status::Rejected: return "rejected";
		case Status::Unchanged: return "unchanged";
		case Status::Timeout: return "timeout";
		case Status::Error: return "error";
	}
	return "error";
}

std::string resultLine (const Result& result)
{
	char numbers[96];
	std::snprintf (numbers, sizeof (numbers), "\"bytes\":%zu,\"seconds\":%.1f", result.bytes, result.seconds);
	return "{\"event\":\"result\",\"nki\":\"" + jsonEscape (result.nki) + "\",\"status\":\"" +
	       statusName (result.status) + "\"," + numbers + ",\"error\":\"" + jsonEscape (result.error) + "\"}";
}

std::string startLine (const std::string& nki)
{
	return "{\"event\":\"start\",\"nki\":\"" + jsonEscape (nki) + "\"}";
}

std::string readyLine (const std::string& plugin, const std::string& version)
{
	return "{\"event\":\"ready\",\"plugin\":\"" + jsonEscape (plugin) + "\",\"version\":\"" + jsonEscape (version) +
	       "\"}";
}

std::string doneLine (int ok, int failed)
{
	return "{\"event\":\"done\",\"ok\":" + std::to_string (ok) + ",\"failed\":" + std::to_string (failed) + "}";
}

bool isKontaktState (const std::vector<char>& data)
{
	if (data.size () < 16)
		return false;
	uint64_t total = 0;
	uint32_t one = 0;
	std::memcpy (&total, data.data (), 8);
	std::memcpy (&one, data.data () + 8, 4);
	return total == data.size () && one == 1 && std::memcmp (data.data () + 12, "hsin", 4) == 0;
}

} // namespace kontakt
