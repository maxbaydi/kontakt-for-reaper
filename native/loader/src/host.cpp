#include "host.h"

#include "settle.h"

#include "pluginterfaces/gui/iplugview.h"
#include "pluginterfaces/vst/ivstaudioprocessor.h"
#include "pluginterfaces/vst/ivstcomponent.h"
#include "pluginterfaces/vst/ivsteditcontroller.h"
#include "public.sdk/source/common/memorystream.h"
#include "public.sdk/source/vst/hosting/hostclasses.h"
#include "public.sdk/source/vst/hosting/module.h"
#include "public.sdk/source/vst/hosting/plugprovider.h"
#include "public.sdk/source/vst/hosting/processdata.h"

#include <windows.h>
#include <ole2.h>
#include <shlobj.h>
#include <shobjidl.h>

#include <atomic>
#include <chrono>
#include <cstdarg>
#include <cstdio>
#include <fstream>
#include <thread>
#include <vector>

using namespace Steinberg;
using namespace Steinberg::Vst;
using Clock = std::chrono::steady_clock;

namespace kontakt {

std::wstring widen (const std::string& utf8)
{
	if (utf8.empty ())
		return {};
	int size = MultiByteToWideChar (CP_UTF8, 0, utf8.c_str (), -1, nullptr, 0);
	std::wstring out (size - 1, L'\0');
	MultiByteToWideChar (CP_UTF8, 0, utf8.c_str (), -1, out.data (), size);
	return out;
}

std::string narrow (const std::wstring& text)
{
	if (text.empty ())
		return {};
	int size = WideCharToMultiByte (CP_UTF8, 0, text.c_str (), -1, nullptr, 0, nullptr, nullptr);
	std::string out (size - 1, '\0');
	WideCharToMultiByte (CP_UTF8, 0, text.c_str (), -1, out.data (), size, nullptr, nullptr);
	return out;
}

namespace {

constexpr double kDropTargetWait = 20.0; // seconds for the editor to register its drop target
constexpr double kPoll = 0.25;           // seconds between state reads
constexpr wchar_t kWindowClass[] = L"KontaktLoaderHost";

void trace (const char* fmt, ...)
{
	va_list args;
	va_start (args, fmt);
	vfprintf (stderr, fmt, args);
	va_end (args);
	fputc ('\n', stderr);
	fflush (stderr);
}

double since (Clock::time_point start)
{
	return std::chrono::duration<double> (Clock::now () - start).count ();
}

void pump (double seconds)
{
	auto end = Clock::now () + std::chrono::duration<double> (seconds);
	MSG msg;
	do
	{
		while (PeekMessageW (&msg, nullptr, 0, 0, PM_REMOVE))
		{
			TranslateMessage (&msg);
			DispatchMessageW (&msg);
		}
		MsgWaitForMultipleObjects (0, nullptr, FALSE, 10, QS_ALLINPUT);
	} while (Clock::now () < end);
}

template <class Interface>
class StaticUnknown : public Interface
{
public:
	tresult PLUGIN_API queryInterface (const TUID iid, void** obj) override
	{
		if (FUnknownPrivate::iidEqual (iid, Interface::iid) || FUnknownPrivate::iidEqual (iid, FUnknown::iid))
		{
			*obj = this;
			return kResultTrue;
		}
		*obj = nullptr;
		return kNoInterface;
	}
	// Owned by the caller's stack frame; the plug-in's reference counting must not delete it.
	uint32 PLUGIN_API addRef () override { return 1000; }
	uint32 PLUGIN_API release () override { return 1000; }
};

class Frame : public StaticUnknown<IPlugFrame>
{
public:
	explicit Frame (HWND window) : hwnd (window) {}
	tresult PLUGIN_API resizeView (IPlugView* view, ViewRect* rect) override
	{
		if (!rect)
			return kInvalidArgument;
		SetWindowPos (hwnd, nullptr, 0, 0, rect->getWidth (), rect->getHeight (),
		              SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE);
		if (view)
			view->onSize (rect);
		return kResultTrue;
	}

private:
	HWND hwnd;
};

class ComponentHandler : public StaticUnknown<IComponentHandler>
{
public:
	tresult PLUGIN_API beginEdit (ParamID) override { return kResultOk; }
	tresult PLUGIN_API performEdit (ParamID, ParamValue) override { return kResultOk; }
	tresult PLUGIN_API endEdit (ParamID) override { return kResultOk; }
	tresult PLUGIN_API restartComponent (int32) override { return kResultOk; }
};

// process() with silent buffers on a background thread, roughly in real time.
class AudioThread
{
public:
	void start (IComponent* component, IAudioProcessor* processor)
	{
		ProcessSetup setup {kRealtime, kSample32, kBlock, 48000.0};
		processor->setupProcessing (setup);
		component->activateBus (kAudio, kOutput, 0, true);
		component->activateBus (kEvent, kInput, 0, true);
		data.prepare (*component, kBlock, kSample32);
		data.numSamples = kBlock;
		component->setActive (true);
		processor->setProcessing (true);
		comp = component;
		proc = processor;
		running = true;
		worker = std::thread ([this] {
			while (running)
			{
				proc->process (data);
				std::this_thread::sleep_for (std::chrono::milliseconds (10));
			}
		});
	}
	void stop ()
	{
		if (!running)
			return;
		running = false;
		worker.join ();
		proc->setProcessing (false);
		comp->setActive (false);
	}
	~AudioThread () { stop (); }

private:
	static constexpr int32 kBlock = 512;
	HostProcessData data;
	IComponent* comp {nullptr};
	IAudioProcessor* proc {nullptr};
	std::atomic<bool> running {false};
	std::thread worker;
};

std::vector<char> componentState (IComponent* component)
{
	auto stream = owned (new MemoryStream ());
	if (component->getState (stream) != kResultOk)
		return {};
	return std::vector<char> (stream->getData (), stream->getData () + stream->getSize ());
}

BOOL CALLBACK findDropWindow (HWND hwnd, LPARAM found)
{
	if (GetPropW (hwnd, L"OleDropTargetInterface"))
	{
		*reinterpret_cast<HWND*> (found) = hwnd;
		return FALSE;
	}
	return TRUE;
}

bool isCode (const void* address)
{
	MEMORY_BASIC_INFORMATION info {};
	if (!VirtualQuery (address, &info, sizeof (info)) || info.State != MEM_COMMIT)
		return false;
	return (info.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE)) != 0;
}

// The IDropTarget that RegisterDragDrop stored on a window of this process, if its vtable is sane.
IDropTarget* dropTargetOf (HWND hwnd)
{
	auto* target = reinterpret_cast<IDropTarget*> (GetPropW (hwnd, L"OleDropTargetInterface"));
	if (!target)
		return nullptr;
	MEMORY_BASIC_INFORMATION info {};
	if (!VirtualQuery (target, &info, sizeof (info)) || info.State != MEM_COMMIT)
		return nullptr;
	auto** vtable = *reinterpret_cast<void***> (target);
	for (int i = 0; i < 7; ++i) // IUnknown + DragEnter, DragOver, DragLeave, Drop
		if (!isCode (vtable[i]))
			return nullptr;
	return target;
}

LRESULT CALLBACK windowProc (HWND hwnd, UINT msg, WPARAM wParam, LPARAM lParam)
{
	return DefWindowProcW (hwnd, msg, wParam, lParam);
}

bool writeAtomically (const std::wstring& path, const std::vector<char>& data)
{
	std::wstring tmp = path + L".tmp";
	{
		std::ofstream out (tmp, std::ios::binary | std::ios::trunc);
		if (!out.write (data.data (), static_cast<std::streamsize> (data.size ())))
			return false;
	}
	return MoveFileExW (tmp.c_str (), path.c_str (), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH) != 0;
}

} // namespace

struct KontaktHost::Impl
{
	HostApplication host;
	VST3::Hosting::Module::Ptr module;
	VST3::Hosting::ClassInfo classInfo;
};

KontaktHost::KontaktHost () : impl (std::make_unique<Impl> ())
{
	PluginContextFactory::instance ().setPluginContext (&impl->host);
	WNDCLASSW cls {};
	cls.lpfnWndProc = windowProc;
	cls.hInstance = GetModuleHandleW (nullptr);
	cls.lpszClassName = kWindowClass;
	RegisterClassW (&cls);
}

// Intentionally keeps the module loaded (see host.h); the process ends with TerminateProcess.
KontaktHost::~KontaktHost ()
{
	impl.release ();
}

bool KontaktHost::open (const std::wstring& pluginPath, std::string& error)
{
	impl->module = VST3::Hosting::Module::create (narrow (pluginPath), error);
	if (!impl->module)
		return false;
	auto factory = impl->module->getFactory ();
	factory.setHostContext (&impl->host);
	for (auto& info : factory.classInfos ())
	{
		if (info.category () == kVstAudioEffectClass)
		{
			impl->classInfo = info;
			return true;
		}
	}
	error = "no audio module class in " + narrow (pluginPath);
	return false;
}

std::string KontaktHost::pluginName () const
{
	return impl->classInfo.name ();
}

std::string KontaktHost::pluginVersion () const
{
	return impl->classInfo.version ();
}

Result KontaktHost::load (const std::string& nkiUtf8, const std::string& outUtf8, const LoadOptions& options)
{
	auto started = Clock::now ();
	Result result {nkiUtf8, Status::Error, 0, 0.0, ""};
	auto fail = [&] (Status status, const std::string& why) {
		result.status = status;
		result.error = why;
		result.seconds = since (started);
		trace ("%s: %s", nkiUtf8.c_str (), why.c_str ());
		return result;
	};
	std::wstring nki = widen (nkiUtf8);
	if (GetFileAttributesW (nki.c_str ()) == INVALID_FILE_ATTRIBUTES)
		return fail (Status::Error, "NKI file not found");

	auto factory = impl->module->getFactory ();
	auto provider = owned (new PlugProvider (factory, impl->classInfo, true));
	if (!provider->initialize ())
		return fail (Status::Error, "plug-in instance failed to initialize");
	IPtr<IComponent> component = provider->getComponentPtr ();
	IPtr<IEditController> controller = provider->getControllerPtr ();
	if (!component || !controller)
		return fail (Status::Error, "plug-in has no component or controller");
	ComponentHandler handler;
	controller->setComponentHandler (&handler);

	AudioThread audio;
	FUnknownPtr<IAudioProcessor> processor (component);
	if (options.process && processor)
		audio.start (component, processor);

	auto view = owned (controller->createView (ViewType::kEditor));
	if (!view)
		return fail (Status::Error, "plug-in has no editor");
	ViewRect size {};
	view->getSize (&size);
	HWND window = CreateWindowExW (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, kWindowClass, L"kontakt-loader",
	                               WS_POPUP | WS_CLIPCHILDREN, 0, 0, size.getWidth (), size.getHeight (),
	                               nullptr, nullptr, GetModuleHandleW (nullptr), nullptr);
	if (options.show)
		ShowWindow (window, SW_SHOWNOACTIVATE);
	Frame frame (window);
	view->setFrame (&frame);

	IShellItem* item = nullptr;
	IDataObject* data = nullptr;
	IDropTarget* target = nullptr;
	auto cleanup = [&] {
		if (data)
			data->Release ();
		if (item)
			item->Release ();
		if (target)
			target->Release ();
		view->removed ();
		view->setFrame (nullptr);
		view = nullptr;
		pump (0.2);
		audio.stop ();
		DestroyWindow (window);
		controller->setComponentHandler (nullptr);
	};
	auto finish = [&] (Status status, const std::string& why) {
		cleanup ();
		return fail (status, why);
	};

	if (view->attached (window, kPlatformTypeHWND) != kResultOk)
	{
		DestroyWindow (window);
		return fail (Status::Error, "editor could not be attached");
	}
	HWND dropWindow = nullptr;
	auto attached = Clock::now ();
	while (!dropWindow && since (attached) < kDropTargetWait)
	{
		pump (kPoll);
		EnumChildWindows (window, findDropWindow, reinterpret_cast<LPARAM> (&dropWindow));
	}
	target = dropWindow ? dropTargetOf (dropWindow) : nullptr;
	if (!target)
		return finish (Status::NoDropTarget, "the editor exposed no usable OLE drop target");
	target->AddRef ();
	pump (0.5);
	auto baseline = componentState (component);

	if (FAILED (SHCreateItemFromParsingName (nki.c_str (), nullptr, IID_PPV_ARGS (&item))) ||
	    FAILED (item->BindToHandler (nullptr, BHID_DataObject, IID_PPV_ARGS (&data))))
		return finish (Status::Error, "could not create a shell data object for the NKI");

	// Kontakt loads a file dropped on its rack area: the right-hand part of the editor.
	RECT rect {};
	GetWindowRect (dropWindow, &rect);
	POINTL point {rect.left + (rect.right - rect.left) * 3 / 4, rect.top + (rect.bottom - rect.top) / 2};
	const DWORD allowed = DROPEFFECT_COPY | DROPEFFECT_MOVE | DROPEFFECT_LINK;
	DWORD effect = allowed;
	target->DragEnter (data, MK_LBUTTON, point, &effect);
	pump (0.1);
	effect = allowed;
	target->DragOver (MK_LBUTTON, point, &effect);
	pump (0.1);
	if (effect == DROPEFFECT_NONE)
	{
		target->DragLeave ();
		return finish (Status::Rejected, "the editor refused the file");
	}
	effect = allowed;
	target->Drop (data, 0, point, &effect);

	SettleTracker tracker (baseline.size (), options.settle, options.timeout);
	auto dropped = Clock::now ();
	std::vector<char> state;
	for (;;)
	{
		pump (kPoll);
		state = componentState (component);
		auto verdict = tracker.feed (state.size (), since (dropped));
		if (verdict == SettleTracker::Verdict::Settled)
			break;
		if (verdict == SettleTracker::Verdict::TimedOutUnchanged)
			return finish (Status::Unchanged, "Kontakt did not load the file (state unchanged)");
		if (verdict == SettleTracker::Verdict::TimedOutChanging)
			return finish (Status::Timeout, "state still changing at the timeout");
	}
	if (!isKontaktState (state))
		return finish (Status::Error, "the plug-in state is not a Kontakt state");
	if (!writeAtomically (widen (outUtf8), state))
		return finish (Status::Error, "could not write " + outUtf8);
	cleanup ();
	result.status = Status::Ok;
	result.bytes = state.size ();
	result.seconds = since (started);
	return result;
}

} // namespace kontakt
