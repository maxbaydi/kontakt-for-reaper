// Unit tests for the pure parts of kontakt-loader: job lines, JSON output, state check, settle logic.
// Built as `loader_tests` and run through CTest (`ctest -C Release`).

#include "../src/protocol.h"
#include "../src/settle.h"

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

namespace {

int failures = 0;

void check (bool ok, const char* what, int line)
{
	if (!ok)
	{
		std::fprintf (stderr, "FAILED line %d: %s\n", line, what);
		++failures;
	}
}
#define CHECK(expr) check ((expr), #expr, __LINE__)

std::vector<char> kontaktState (size_t payload)
{
	std::vector<char> data (16 + payload, '\x5a');
	uint64_t total = data.size ();
	std::memcpy (data.data (), &total, 8);
	uint32_t one = 1;
	std::memcpy (data.data () + 8, &one, 4);
	std::memcpy (data.data () + 12, "hsin", 4);
	return data;
}

void testJobLines ()
{
	using kontakt::Job;
	Job job;
	CHECK (kontakt::parseJob ("C:\\Lib\\Инструмент.nki\tC:\\cache\\a.kontaktblob\r", job));
	CHECK (job.nki == "C:\\Lib\\Инструмент.nki");
	CHECK (job.out == "C:\\cache\\a.kontaktblob");
	CHECK (!kontakt::parseJob ("", job));
	CHECK (!kontakt::parseJob ("no tab here", job));
	CHECK (!kontakt::parseJob ("\tC:\\out.bin", job));
	CHECK (!kontakt::parseJob ("C:\\a.nki\t", job));
	CHECK (!kontakt::parseJob ("C:\\a.nki\tC:\\b\tC:\\c", job));
}

void testJson ()
{
	CHECK (kontakt::jsonEscape ("plain") == "plain");
	CHECK (kontakt::jsonEscape ("a\"b\\c") == "a\\\"b\\\\c");
	CHECK (kontakt::jsonEscape ("line\nnext\ttab\x01") == "line\\nnext\\ttab\\u0001");
	CHECK (kontakt::jsonEscape ("Инструмент") == "Инструмент");

	kontakt::Result result {"C:\\a \"b\".nki", kontakt::Status::Ok, 364535, 9.54, ""};
	CHECK (kontakt::resultLine (result) ==
	       "{\"event\":\"result\",\"nki\":\"C:\\\\a \\\"b\\\".nki\",\"status\":\"ok\","
	       "\"bytes\":364535,\"seconds\":9.5,\"error\":\"\"}");
	kontakt::Result failed {"x.nki", kontakt::Status::NoDropTarget, 0, 20.0, "no OLE drop target"};
	CHECK (kontakt::resultLine (failed).find ("\"status\":\"no_drop_target\"") != std::string::npos);
	CHECK (kontakt::resultLine (failed).find ("\"error\":\"no OLE drop target\"") != std::string::npos);
	CHECK (std::string (kontakt::statusName (kontakt::Status::Unchanged)) == "unchanged");
	CHECK (std::string (kontakt::statusName (kontakt::Status::Timeout)) == "timeout");
	CHECK (std::string (kontakt::statusName (kontakt::Status::Rejected)) == "rejected");
	CHECK (std::string (kontakt::statusName (kontakt::Status::Error)) == "error");
}

void testStateCheck ()
{
	auto good = kontaktState (100);
	CHECK (kontakt::isKontaktState (good));
	auto truncated = good;
	truncated.pop_back ();
	CHECK (!kontakt::isKontaktState (truncated));
	auto wrongMagic = good;
	wrongMagic[12] = 'x';
	CHECK (!kontakt::isKontaktState (wrongMagic));
	CHECK (!kontakt::isKontaktState (std::vector<char> (8, 0)));
}

void testSettle ()
{
	using kontakt::SettleTracker;
	using V = SettleTracker::Verdict;

	SettleTracker loads (4241, 3.0, 60.0);
	CHECK (loads.feed (4241, 0.25) == V::Waiting);  // nothing yet
	CHECK (loads.feed (364548, 0.5) == V::Waiting); // the jump
	CHECK (loads.moved ());
	CHECK (loads.feed (364549, 1.0) == V::Waiting); // byte noise is not a change
	CHECK (loads.feed (364546, 3.4) == V::Waiting);
	CHECK (loads.feed (364548, 3.5) == V::Settled); // 3 s after the jump

	SettleTracker grows (4241, 3.0, 60.0); // a second large step restarts the wait
	CHECK (grows.feed (400000, 0.5) == V::Waiting);
	CHECK (grows.feed (900000, 3.0) == V::Waiting);
	CHECK (grows.feed (900100, 5.9) == V::Waiting);
	CHECK (grows.feed (900100, 6.0) == V::Settled);

	SettleTracker never (4241, 3.0, 10.0);
	CHECK (never.feed (4245, 5.0) == V::Waiting);
	CHECK (never.feed (4241, 10.0) == V::TimedOutUnchanged);
	CHECK (!never.moved ());

	SettleTracker busy (4241, 3.0, 10.0);
	CHECK (busy.feed (300000, 1.0) == V::Waiting);
	CHECK (busy.feed (600000, 3.5) == V::Waiting);
	CHECK (busy.feed (900000, 6.0) == V::Waiting);
	CHECK (busy.feed (1200000, 8.5) == V::Waiting);
	CHECK (busy.feed (1500000, 10.0) == V::TimedOutChanging);

	SettleTracker back (4241, 3.0, 60.0); // the state jumps and falls back: nothing was loaded
	CHECK (back.feed (364548, 0.5) == V::Waiting);
	CHECK (back.feed (4300, 1.0) == V::Waiting);
	CHECK (back.feed (4300, 5.0) == V::Waiting);
	CHECK (back.feed (4300, 60.0) == V::TimedOutUnchanged);
}

} // namespace

int main ()
{
	testJobLines ();
	testJson ();
	testStateCheck ();
	testSettle ();
	if (failures)
		std::fprintf (stderr, "%d check(s) failed\n", failures);
	else
		std::printf ("all loader tests passed\n");
	return failures ? 1 : 0;
}
