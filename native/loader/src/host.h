// KontaktHost: a minimal VST3 host that loads NKI files into Kontakt the way a user would.
//
// The Kontakt module is loaded once. Every load() creates a fresh plug-in instance, attaches its
// editor to a hidden window, drops the NKI on the editor through OLE (Kontakt 8's editor is a Qt
// window that accepts files only via RegisterDragDrop), waits until the state settles (see
// settle.h), writes the component state atomically and tears the instance down again.
// The module is never unloaded: Kontakt's Qt and loader threads outlive its components.
#pragma once

#include "protocol.h"

#include <memory>
#include <string>

namespace kontakt {

struct LoadOptions
{
	double timeout = 120.0; // seconds after the drop
	double settle = 3.0;    // seconds without a significant state change
	bool show = false;      // show the editor window (debugging)
	bool process = true;    // run process() with silent buffers while loading
};

class KontaktHost
{
public:
	KontaktHost ();
	~KontaktHost ();

	// Load the plug-in module (a .vst3 file or bundle) and pick its audio module class.
	bool open (const std::wstring& pluginPath, std::string& error);
	std::string pluginName () const;
	std::string pluginVersion () const;

	Result load (const std::string& nkiUtf8, const std::string& outUtf8, const LoadOptions& options);

private:
	struct Impl;
	std::unique_ptr<Impl> impl;
};

std::wstring widen (const std::string& utf8);
std::string narrow (const std::wstring& text);

} // namespace kontakt
