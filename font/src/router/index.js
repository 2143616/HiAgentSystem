import { createRouter, createWebHistory} from "vue-router"
// import Login from '../views/login.vue'
// import Register from '../views/register.vue'

const routes = [
    {
        path: "/login",
        component: ()=> import('../components/login/login.vue'),
    },
    {
        path: "/home",
        component: ()=> import('../components/home.vue'),
        children: [
            {
                path: "real-time",
                component: ()=> import('../components/videoRealTime/video-real-time.vue'),
                children: [
                    {
                        path: "small-screen",
                        name: "video_all",
                        component: ()=> import('../components/videoRealTime/video_all.vue'),
                    },
                    {
                        path: "large-screen",
                        component: ()=> import('../components/videoRealTime/video_split.vue'),
                    },
                    {
                        path: "change",
                        component: ()=> import('../components/videoRealTime/change.vue'),
                    }
                ]
            },

            {
                path: "videotape",
                component: ()=> import('../components/videoTape/video_tape.vue'),
                children: [
                        {
                            path: "date",
                            component: ()=> import('../components/videoTape/video_list_show.vue'),
                        },
                ]
            },

            {
                path: "streamTest",
                component: ()=> import('../components/streamTest.vue'),
            },
            {   
                path: "meeting-room",
                component: ()=> import("../components/meeting-room/meeting_room.vue")
            },
            {
                path: "test-agent",
                component: ()=> import('../components/TestAgent/test_agent.vue'),
                children: [
                        {
                            path: "gui-agent",
                            component: ()=> import('../components/TestAgent/gui_agent.vue'),
                        },
                        {
                            path: "gui-agent-v2",
                            component: ()=> import('../components/TestAgent/gui_agent_v2.vue'),
                        },
			{
			    path: "task-split",
			    component: ()=> import('../components/TestAgent/task_split.vue'),
			},
			{
			    path: "case-split",
			    component: ()=> import('../components/TestAgent/case_split.vue'),
			},
                        {
                            path: "execute-judge",
                            component: ()=> import('../components/TestAgent/execute_judge.vue'),
                        },
                        {
                            path: "test-point",
                            component: ()=> import('../components/TestAgent/test_point.vue'),
                        },
                        {
                            path: "test-case",
                            component: ()=> import('../components/TestAgent/test_case.vue'),
                        },
                        {
                            path: "demand-list",
                            component: ()=> import('../components/TestAgent/demand_list.vue'),
                        },
                        {
                            path: "test-message",
                            component: ()=> import('../components/TestAgent/test_message.vue'),
                        },
                        {
                            path: "test-result-report",
                            component: ()=> import('../components/TestAgent/test_result_report.vue'),
                        },
                        {
                            path: "kb-chat",
                            component: ()=> import('../components/TestAgent/kb_chat.vue'),
                        },
                ]
            },
            {
                path: "video-detect",
                component: ()=> import('../components/video_detect/video_detect.vue'),
            },
            {
                path: "test",
                component: ()=> import('../components/video_test.vue'),
            },
            {
                path: "lmm-search",
                component: ()=> import('../components/lmm/lmm_search.vue'),
            },
            {
                path: "requirement-outline",
                component: ()=> import('../components/RequirementOutline/Index.vue'),
                redirect: '/home/requirement-outline/generate',
                children: [
                    {
                        path: "generate",
                        component: ()=> import('../components/RequirementOutline/Generate.vue'),
                    },
                    {
                        path: "defect-recommendation",
                        component: ()=> import('../components/RequirementOutline/defect_recommendation.vue'),
                    },
                ]
            },
            {
                path: "system",
                component: ()=> import('../components/system/system_manage.vue'),
                children: [
                        {
                            path: "user",
                            component: ()=> import('../components/system/user.vue'),
                        },
                        {
                            path: "params",
                            component: ()=> import('../components/system/params.vue'),
                        },
                ]
            },
        ]
    },
]

const router = createRouter({
    history: createWebHistory(),
    routes: routes
})

export default router
