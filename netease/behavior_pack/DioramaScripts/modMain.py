from mod.common.mod import Mod
import mod.client.extraClientApi as api


def _probe_enabled():
    try:
        from DioramaScripts.probe_config import ENABLED
        return bool(ENABLED)
    except Exception:
        return False


@Mod.Binding(name="DioramaCN", version="0.6.0")
class DioramaMod(object):
    @Mod.InitClient()
    def start(self):
        api.RegisterSystem("DioramaCN", "MapClient", "DioramaScripts.client.MapClient")
        if _probe_enabled():
            try:
                api.RegisterSystem("DioramaCN", "ProbeClient", "DioramaScripts.probe.ProbeClient")
            except Exception as exc:
                print('[DioramaProbe] register client failed: %r' % (exc,))

    @Mod.DestroyClient()
    def stop(self):
        pass

    @Mod.InitServer()
    def server(self):
        import mod.server.extraServerApi as server
        server.RegisterSystem("DioramaCN", "MapServer", "DioramaScripts.server.MapServer")
        if _probe_enabled():
            try:
                server.RegisterSystem("DioramaCN", "ProbeServer", "DioramaScripts.probe.ProbeServer")
            except Exception as exc:
                print('[DioramaProbe] register server failed: %r' % (exc,))

    @Mod.DestroyServer()
    def shutdown(self):
        pass
