#include "settle.h"

namespace kontakt {

bool significantChange (size_t a, size_t b)
{
	size_t diff = a > b ? a - b : b - a;
	size_t smaller = a < b ? a : b;
	return diff > 256 && diff * 100 > smaller;
}

SettleTracker::SettleTracker (size_t baseline_, double settleSeconds, double timeoutSeconds)
: baseline (baseline_), reference (baseline_), settle (settleSeconds), timeout (timeoutSeconds)
{
}

SettleTracker::Verdict SettleTracker::feed (size_t size, double seconds)
{
	if (significantChange (size, reference))
	{
		reference = size;
		lastChange = seconds;
		movedOnce = true;
	}
	bool loaded = significantChange (size, baseline);
	if (movedOnce && loaded && seconds - lastChange >= settle)
		return Verdict::Settled;
	if (seconds >= timeout)
		return loaded ? Verdict::TimedOutChanging : Verdict::TimedOutUnchanged;
	return Verdict::Waiting;
}

} // namespace kontakt
