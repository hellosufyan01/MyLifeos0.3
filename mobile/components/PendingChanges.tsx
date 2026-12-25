import { useCallback, useState } from 'react';
import { Alert, Button, Text, View } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { changes, discard } from '../lib/offline';

export function PendingChanges({server,onChanged}:{server:string;onChanged:()=>void}) {
  const [items,setItems]=useState<{id:number;label:string;error?:string}[]>([]);
  const load=useCallback(async()=>{
    if(!server) return;
    const queued=await changes(server);
    setItems(queued.map(change=>{
      const payload=JSON.parse(change.payload);
      const label=change.action==='record'?payload.path:change.action==='create'?'New task':'Complete task';
      return {id:change.id,label,error:change.error||undefined};
    }));
  },[server]);
  useFocusEffect(useCallback(()=>{
    void load();
    const timer=setInterval(()=>void load(),3000);
    return ()=>clearInterval(timer);
  },[load]));
  if(!items.length) return null;
  return <View style={{gap:5}}>
    <Text style={{color:'#fff'}}>{items.length} pending changes</Text>
    {items.map(item=><View key={item.id}>
      <Text style={{color:'#ddd'}}>{item.label}{item.error?' · '+item.error:''}</Text>
      <Button title="Discard pending change" onPress={()=>Alert.alert('Discard change?',
        'The queued change will be removed. The server version will be kept.',[
        {text:'Keep',style:'cancel'},{text:'Discard',style:'destructive',onPress:()=>{
          void discard(item.id).then(load).then(onChanged);
        }}
      ])}/>
    </View>)}
  </View>;
}
