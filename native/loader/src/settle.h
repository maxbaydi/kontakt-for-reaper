// When is Kontakt done loading a dropped instrument?
//
// Kontakt rewrites a few bytes of its state all the time (script and UI bookkeeping), so the state
// never becomes byte-identical. Loading shows up as a jump in size. A size change counts only when
// it is larger than 256 bytes and 1 % of the smaller size. The state has settled when it differs
// significantly from the pre-drop baseline and has not changed significantly for `settle` seconds.
#pragma once

#include <cstddef>

namespace kontakt {

bool significantChange (size_t a, size_t b);

class SettleTracker
{
public:
	enum class Verdict
	{
		Waiting,
		Settled,
		TimedOutUnchanged, // at the timeout the state is (again) close to the baseline
		TimedOutChanging   // at the timeout the state is loaded but still changing
	};

	SettleTracker (size_t baseline, double settleSeconds, double timeoutSeconds);

	// Feed the current state size, seconds since the drop.
	Verdict feed (size_t size, double seconds);
	bool moved () const { return movedOnce; }

private:
	size_t baseline;
	size_t reference;
	double settle;
	double timeout;
	double lastChange {0.0};
	bool movedOnce {false};
};

} // namespace kontakt
