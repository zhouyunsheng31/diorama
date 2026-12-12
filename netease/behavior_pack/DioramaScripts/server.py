"""Server-owned positions only. No client commands or world edits."""
import mod.server.extraServerApi as api
from DioramaScripts.atlas import coordinate


class MapServer(api.GetServerSystemCls()):
    def __init__(self, namespace, name):
        super(MapServer,self).__init__(namespace,name)
        self.factory = api.GetEngineCompFactory()
        self.blocks = self.factory.CreateBlockInfo(api.GetLevelId())
        self.ticks = 0
        self.index = 0
        for event,callback in [('DestroyBlockEvent',self.changed),('EntityPlaceBlockAfterServerEvent',self.changed),
                               ('PlayerDieEvent',self.died),('OnScriptTickServer',self.tick)]:
            self.ListenForEvent(api.GetEngineNamespace(),api.GetEngineSystemName(),event,self,callback)

    def snapshot(self, player):
        pos = self.factory.CreatePos(player).GetFootPos()
        if pos:
            return dict(dim=self.factory.CreateDimension(player).GetEntityDimensionId(),
                        pos=list(coordinate(pos)))

    def changed(self,args):
        who = args.get('playerId') or args.get('entityId')
        if who and who in api.GetPlayerList():
            self.NotifyToClient(who,'DioramaEdit',dict(dim=args['dimensionId'],
                pos=[args['x'],args['y'],args['z']]))

    def died(self, args):
        player = args['id']
        data = self.snapshot(player)
        if data:
            self.NotifyToClient(player,'DioramaDeath',data)

    def tick(self, args):
        self.ticks += 1
        if self.ticks%15:
            return
        players = api.GetPlayerList()
        if not players:
            return
        player = players[self.index%len(players)]
        self.index += 1
        data = self.snapshot(player)
        if not data:
            return
        x,y,z = data['pos']
        data['light'] = [self.blocks.GetBlockLightLevel((x+i,y+1,z+j),data['dim'])
                         for j in range(-12,13,4) for i in range(-12,13,4)]
        self.NotifyToClient(player,'DioramaLight',data)

    def Destroy(self):
        for event,callback in [('DestroyBlockEvent',self.changed),('EntityPlaceBlockAfterServerEvent',self.changed),
                               ('PlayerDieEvent',self.died),('OnScriptTickServer',self.tick)]:
            self.UnListenForEvent(api.GetEngineNamespace(),api.GetEngineSystemName(),event,self,callback)
