from mod.common.mod import Mod
import mod.client.extraClientApi as api


@Mod.Binding(name="DioramaCN", version="0.6.0")
class DioramaMod(object):
    @Mod.InitClient()
    def start(self):
        api.RegisterSystem("DioramaCN", "MapClient", "DioramaScripts.client.MapClient")

    @Mod.DestroyClient()
    def stop(self):
        pass

    @Mod.InitServer()
    def server(self):
        import mod.server.extraServerApi as server
        server.RegisterSystem("DioramaCN", "MapServer", "DioramaScripts.server.MapServer")

    @Mod.DestroyServer()
    def shutdown(self):
        pass
