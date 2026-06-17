<template>

  <div class="main">

    <div class="floor">
        <div class="floor_content">
          <el-menu mode="horizontal" background-color="#545c64" text-color="#fff" class="floor-menu">
            <el-menu-item> 九层 </el-menu-item>
          </el-menu>
          <el-form inline="true" class="form">
            <el-form-item class="item" v-for="room in roomsOnFloor9" :key="room.id">
              <el-card class="card">
                <p>会议室编号：{{ room.id }}</p>
                <p>是否空闲: 
                  <span :style="{ color: room.count > 0 ? 'red' : 'green' }">
                    {{ room.count > 0 ? '否' : '是' }}
                  </span>
                </p>
                <p class="small-text">当前人数：{{ room.count }}</p>
              </el-card>
            </el-form-item>
          </el-form>
        </div>
        <div class="floor_map">
            <el-menu mode="horizontal" background-color="#545c64" text-color="#fff" class="floor-menu">
                <el-menu-item>平面示意图</el-menu-item>
                <el-menu-item></el-menu-item><el-menu-item></el-menu-item>
                <el-menu-item @click="dialogVisible=true">问题反馈</el-menu-item>
            </el-menu>
            <el-dialog v-model="dialogVisible" title="扫码填写表单" center width="400">
                <el-image style="width: 360px; height: 360px" :src="src0" :zoom-rate="1.2" :max-scale="7" :min-scale="0.2" :preview-src-list="srcList0" :initial-index="0" fit="cover" />
            </el-dialog>
            <el-image :src="src1" :zoom-rate="1.2" :max-scale="7" :min-scale="0.2" :preview-src-list="srcList" :initial-index="0" fit="cover" />
        </div>
    </div>
<div class="floor">
        <div class="floor_content">
          <el-menu mode="horizontal" background-color="#545c64" text-color="#fff" class="floor-menu">
            <el-menu-item> 五层 </el-menu-item>
          </el-menu>
          <el-form inline="true" class="form">
            <el-form-item class="item" v-for="room in roomsOnFloor5" :key="room.id">
              <el-card class="card">
                <p>会议室编号：{{ room.id }}</p>
                <p>是否空闲: 
                  <span :style="{ color: room.count > 0 ? 'red' : 'green' }">
                    {{ room.count > 0 ? '否' : '是' }}
                  </span>
                </p>
                <p class="small-text">当前人数：{{ room.count }}</p>
              </el-card>
            </el-form-item>
          </el-form>
        </div>
        <div class="floor_map">
            <el-menu mode="horizontal" background-color="#545c64" text-color="#fff" class="floor-menu">
                <el-menu-item>平面示意图</el-menu-item>
                <el-menu-item></el-menu-item><el-menu-item></el-menu-item>
                <el-menu-item @click="dialogVisible=true">问题反馈</el-menu-item>
            </el-menu>
            <el-image :src="src3" :zoom-rate="1.2" :max-scale="7" :min-scale="0.2" :preview-src-list="srcList3" :initial-index="2" fit="cover" />
        </div>
    </div>
    <div class="floor">
        <div class="floor_content">
          <el-menu mode="horizontal" background-color="#545c64" text-color="#fff" class="floor-menu">
            <el-menu-item> 四层 </el-menu-item>
          </el-menu>
          <el-form inline="true" class="form">
            <el-form-item class="item" v-for="room in roomsOnFloor4" :key="room.id">
              <el-card class="card">
                <p>会议室编号：{{ room.id }}</p>
                <p>是否空闲: 
                  <span :style="{ color: room.count > 0 ? 'red' : 'green' }">
                    {{ room.count > 0 ? '否' : '是' }}
                  </span>
                </p>
                <p class="small-text">当前人数：{{ room.count }}</p>
              </el-card>
            </el-form-item>
          </el-form>
        </div>
        <div class="floor_map">
            <el-menu mode="horizontal" background-color="#545c64" text-color="#fff" class="floor-menu">
                <el-menu-item>平面示意图</el-menu-item>
                <el-menu-item></el-menu-item><el-menu-item></el-menu-item>
                <el-menu-item @click="dialogVisible=true">问题反馈</el-menu-item>
            </el-menu>
            <el-image :src="src2" :zoom-rate="1.2" :max-scale="7" :min-scale="0.2" :preview-src-list="srcList" :initial-index="1" fit="cover" />
        </div>
    </div>

    

  </div>
</template>



<script>
import axios from 'axios';
import { ref } from 'vue';

export default {
  setup() {
    const dialogVisible = ref(false);
    return {
      dialogVisible,
    }
  },
  data() {
    return {
      rooms: [],
      src0: '/static/img/meeting_room/qr.jpg',
      src1: '/static/img/meeting_room/floor9.png',
      src2: '/static/img/meeting_room/floor4.png',
      src3: '/static/img/meeting_room/floor5.png',
      srcList0: ['/static/img/meeting_room/qr.jpg'],
      srcList: ['/static/img/meeting_room/floor9.png', '/static/img/meeting_room/floor.png'],
      srcList2: ['/static/img/meeting_room/floor4.png', '/static/img/meeting_room/floor.png'],
      srcList3: ['/static/img/meeting_room/floor5.png', '/static/img/meeting_room/floor.png'],
    }
  },
  computed: {
    roomsOnFloor9() {
      return this.rooms.filter(room => room.floor === 9);
    },
    roomsOnFloor4() {
      return this.rooms.filter(room => room.floor === 4);
    },
    roomsOnFloor5() {
      return this.rooms.filter(room => room.floor === 5);
    },
  },
  methods: {
    async fetchRooms() {
      const response = await axios.get('http://192.168.0.80:12104/cv/ai_video/meeting_rooms');
      console.log(response.data);  // 打印接收到的数据
      this.rooms = response.data.map(({ roomNo, floor, count }) => ({ id: roomNo, floor, count }));
    },
  },
  created() {
    this.fetchRooms();
    this.interval = setInterval(this.fetchRooms, 1000);
  },
  beforeDestroy() {
    clearInterval(this.interval);
  },
}
</script>


<style scoped>
.main {
  width: 100%;
}
.floor {
  display: flex;
  width: 100%;
}
.floor_content {
  width: 70%;
}
.floor_map {
  width: 30%;
}
.form {
  display: flex;
  width: 100%;
}
.item {
  width: 100%; /* 保持每个 form-item 一致的宽度 */
}
.card {
  width: 100%;
  height: 240px;
  font-size: 20px;
}
.floor-menu {
  width: 100%; /* 让 menu 占满父级宽度 */
}
.el-image {
  width: 100%;
  height: 240px;
}
.small-text {
  font-size: 16px; /* 根据需要调整字体大小 */
}
</style>
