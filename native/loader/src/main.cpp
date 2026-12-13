// kontakt-loader: loads NKI files into Kontakt (VST3) and writes each instrument's plug-in state.
//
// usage: kontakt-loader --plugin <Kontakt 8.vst3> [--timeout 120] [--settle 3] [--show] [--no-process]
// Jobs come on stdin, results go to stdout as JSON lines (see protocol.h); diagnostics go to stderr.
// Other lines on stdout may come from Kontakt itself and must be ignored by the reader.
// exit codes: 0 every job ok, 1 some jobs failed, 2 bad arguments, 3 the plug-in could not be loaded

#include "host.h"
#include "protocol.h"

#include <windows.h>
#include <fcntl.h>
#include <io.h>
#include <ole2.h>

#include <cstdio>
#include <iostream>
#include <string>

namespace {

void emit (const std::string& line)
{
	std::fwrite (line.data (), 1, line.size (), stdout);
	std::fputc ('\n', stdout);
	std::fflush (stdout);
}

[[noreturn]] void quit (int code)
{
	std::fflush (stdout);
	std::fflush (stderr);
	// Kontakt's threads outlive its components; normal process teardown would crash in its DLL.
	TerminateProcess (GetCurrentProcess (), static_cast<UINT> (code));
	ExitProcess (static_cast<UINT> (code));
}

} // namespace

int wmain (int argc, wchar_t** argv)
{
	_setmode (_fileno (stdout), _O_BINARY);
	std::wstring plugin;
	kontakt::LoadOptions options;
	for (int i = 1; i < argc; ++i)
	{
		std::wstring key = argv[i];
		auto next = [&] () -> std::wstring { return i + 1 < argc ? argv[++i] : L""; };
		if (key == L"--plugin")
			plugin = next ();
		else if (key == L"--timeout")
			options.timeout = _wtof (next ().c_str ());
		else if (key == L"--settle")
			options.settle = _wtof (next ().c_str ());
		else if (key == L"--show")
			options.show = true;
		else if (key == L"--no-process")
			options.process = false;
		else
		{
			std::fprintf (stderr, "unknown argument: %ls\n", key.c_str ());
			quit (2);
		}
	}
	if (plugin.empty () || options.timeout <= 0 || options.settle <= 0)
	{
		std::fprintf (stderr, "usage: kontakt-loader --plugin <Kontakt.vst3> [--timeout s] [--settle s] "
		                      "[--show] [--no-process] < jobs\n");
		quit (2);
	}
	if (FAILED (OleInitialize (nullptr)))
		quit (3);

	kontakt::KontaktHost host;
	std::string error;
	if (!host.open (plugin, error))
	{
		emit ("{\"event\":\"fatal\",\"error\":\"" + kontakt::jsonEscape (error) + "\"}");
		quit (3);
	}
	emit (kontakt::readyLine (host.pluginName (), host.pluginVersion ()));

	int ok = 0;
	int failed = 0;
	std::string line;
	while (std::getline (std::cin, line))
	{
		kontakt::Job job;
		if (!kontakt::parseJob (line, job))
		{
			if (!line.empty () && line != "\r")
				std::fprintf (stderr, "ignored malformed job line\n");
			continue;
		}
		emit (kontakt::startLine (job.nki));
		auto result = host.load (job.nki, job.out, options);
		(result.status == kontakt::Status::Ok ? ok : failed)++;
		emit (kontakt::resultLine (result));
	}
	emit (kontakt::doneLine (ok, failed));
	quit (failed ? 1 : 0);
}
