import { useEffect } from 'react';
import { Text } from 'react-native';
import { Tabs, useRouter } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import * as Notifications from 'expo-notifications';

Notifications.setNotificationHandler({handleNotification:async()=>({
  shouldShowBanner:true,shouldShowList:true,shouldPlaySound:true,shouldSetBadge:false})});

const tab=(title:string,mark:string)=>({title,tabBarIcon:({color}:{color:string})=>
  <Text style={{color,fontSize:20}} accessibilityElementsHidden importantForAccessibility="no">{mark}</Text>});
export default function Layout() {
  const router=useRouter();
  useEffect(()=>{
    const opened=Notifications.addNotificationResponseReceivedListener(()=>router.navigate('/planner'));
    return ()=>opened.remove();
  },[router]);
  return <><StatusBar style="light"/><Tabs screenOptions={{
    headerStyle:{backgroundColor:'#191b34'},headerTintColor:'#ffffff',sceneStyle:{backgroundColor:'#111326'},
    tabBarStyle:{backgroundColor:'#191b34',borderTopColor:'#33375a'},tabBarActiveTintColor:'#c3bcff',tabBarInactiveTintColor:'#a2adc8'
  }}>
    <Tabs.Screen name="index" options={tab('Tasks','✓')}/>
    <Tabs.Screen name="records" options={tab('Records','☰')}/>
    <Tabs.Screen name="planner" options={tab('Planner','◷')}/>
    <Tabs.Screen name="calendar" options={tab('Calendar','▦')}/>
    <Tabs.Screen name="settings" options={tab('Settings','⚙')}/>
    <Tabs.Screen name="account" options={{title:'Account',href:null}}/>
    <Tabs.Screen name="notifications" options={{title:'Notifications',href:null}}/>
    <Tabs.Screen name="about" options={{title:'About',href:null}}/>
  </Tabs></>;
}
